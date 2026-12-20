"""Parts of a merge, one at a time: entry, svn outputs, copies, diffs."""

import asyncio
import base64
import hashlib
import os
import subprocess
from pathlib import Path

import pytest
from svn_support import SVN

from angel_service.config import load_config
from angel_service.config.model import Repository, SvnConfig
from angel_service.merge.commit import find_commit, search_commit
from angel_service.merge.diffs import DiffsError, Shown, pack, unpack
from angel_service.merge.entry import read_merge
from angel_service.merge.files import content_digest, copied_from
from angel_service.merge.prepare import _branch_revision, _merged
from angel_service.merge.status import (
    check_states,
    copy_sources,
    parse_diff,
    parse_status,
)
from angel_service.merge.workspace import Workspace
from angel_service.refusal import Refusal
from angel_service.signature.canonical import canonical_bytes
from angel_service.sources.svn import Answer, Svn, SvnError

ITEM = {"repo": "playbooks", "revision": 12}


def _merge(**changes: object) -> dict[str, object]:
    return {"message": "web: corrige", "merges": [ITEM]} | changes


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ([], "invalid_request"),
        ({"message": "m"}, "invalid_request"),
        (_merge(extra=1), "invalid_request"),
        (_merge(message=""), "invalid_request"),
        (_merge(message="x" * 501), "invalid_request"),
        (_merge(message=7), "invalid_request"),
        (_merge(message="a\tb"), "invalid_request"),
        (_merge(message="a\u0085b"), "invalid_request"),
        (_merge(message="ok\nAngel-Request: x"), "invalid_request"),
        (_merge(merges=[]), "invalid_request"),
        (_merge(merges=[ITEM] * 11), "invalid_request"),
        (_merge(merges="playbooks"), "invalid_request"),
        (_merge(merges=[ITEM, ITEM]), "invalid_request"),
        (_merge(merges=[{"repo": "playbooks"}]), "invalid_request"),
        (_merge(merges=[ITEM | {"branch": "b"}]), "invalid_request"),
        (_merge(merges=["playbooks"]), "invalid_request"),
        (_merge(merges=[ITEM | {"revision": True}]), "invalid_request"),
        (_merge(merges=[ITEM | {"revision": "12"}]), "invalid_request"),
        (_merge(merges=[ITEM | {"revision": 0}]), "invalid_request"),
        (_merge(merges=[ITEM | {"revision": 2**31}]), "invalid_request"),
        (_merge(merges=[ITEM | {"repo": "autre"}]), "repository_not_found"),
    ],
)
def test_7_1_entry_refused(config_file, value, code) -> None:
    """R-ARC-1: the service checks what it receives, as from an agent."""
    with pytest.raises(Refusal) as refused:
        read_merge(value, load_config(config_file))
    assert refused.value.code == code


def test_7_1_entry_read(config_file) -> None:
    entry = read_merge(_merge(message="ligne 1\nligne 2"), load_config(config_file))
    assert entry.normalised() == {
        "message": "ligne 1\nligne 2",
        "merges": [{"repo": "playbooks", "revision": 12}],
    }


def _status(*entries: str) -> bytes:
    return (
        "<status><target path='.'>" + "".join(entries) + "</target></status>"
    ).encode()


def _entry(path: str, **status: str) -> str:
    attributes = " ".join(
        f'{key.replace("_", "-")}="{value}"' for key, value in status.items()
    )
    return f'<entry path="{path}"><wc-status {attributes}/></entry>'


def test_status_kept_and_left_out() -> None:
    changes = parse_status(
        _status(
            _entry(".", item="normal", props="none"),
            _entry("ext", item="external", props="none"),
            _entry("arbre", item="normal", props="none", tree_conflicted="true"),
            _entry("copie/f", item="normal", props="none", copied="true"),
            _entry("p", item="conflicted", props="normal"),
            _entry("q", item="normal", props="conflicted"),
            _entry("x", item="unversioned", props="none"),
        )
    )
    assert [(change.path, change.item, change.conflicted) for change in changes] == [
        ("arbre", "normal", True),
        ("copie/f", "added", False),
        ("p", "conflicted", True),
        ("q", "normal", True),
        ("x", "unversioned", False),
    ]
    with pytest.raises(SvnError, match="état inattendu unversioned"):
        check_states(changes[1:2] + changes[4:])


@pytest.mark.parametrize(
    "output",
    [
        b"<status",
        b"<status><entry path='a'/></status>",
        b"<!DOCTYPE s [<!ENTITY a 'aaaa'>]><status>&a;</status>",
    ],
)
def test_status_unreadable(output) -> None:
    with pytest.raises(SvnError):
        parse_status(output)


def test_diff_facts() -> None:
    diff = (
        b"Index: bin.dat\n"
        b"Cannot display: file marked as a binary type.\n"
        b"Index: a.txt\n"
        b"+Added: not a property, a line of the file\n"
        b"Property changes on: a.txt\n"
        b"Added: svn:executable\n"
        b"## -0,0 +1 ##\n"
        b"+*\n"
        b"Modified: couleur\n"
        b"Deleted: svn:mergeinfo\n"
    )
    facts = parse_diff(diff)
    assert facts.binary == {"bin.dat"}
    assert facts.properties == {"a.txt": {"svn:executable", "couleur", "svn:mergeinfo"}}
    with pytest.raises(SvnError, match="chemin illisible"):
        parse_diff(b"Index: \xff\n")


def test_copy_sources() -> None:
    info = (
        b"<info><entry path='c'><repository><root>svn://h/r</root></repository>"
        b"<wc-info><copy-from-url>svn://h/r/b/%C3%A9%20t</copy-from-url>"
        b"<copy-from-rev>4</copy-from-rev></wc-info></entry>"
        b"<entry path='d'><repository><root>svn://h/r</root></repository>"
        b"<wc-info/></entry>"
        b"<entry path='e'><repository><root>svn://h/r</root></repository>"
        b"<wc-info><copy-from-url>svn://autre/r/x</copy-from-url>"
        b"<copy-from-rev>4</copy-from-rev></wc-info></entry></info>"
    )
    assert copy_sources(info) == {"c": "/b/é t@4"}
    copies = {"d": "/b/d@4", "f": "/b/f@3"}
    assert copied_from("d/e/g.txt", copies) == "/b/d/e/g.txt@4"
    assert copied_from("f", copies) == "/b/f@3"
    assert copied_from("g", copies) is None


def test_content_digest(tmp_path: Path) -> None:
    (tmp_path / "fichier").write_bytes(b"abc")
    (tmp_path / "dossier").mkdir()
    (tmp_path / "lien").symlink_to("fichier")
    os.mkfifo(tmp_path / "tube")
    assert content_digest(tmp_path, "fichier")[1] == 3
    assert content_digest(tmp_path, "dossier") == (None, None)
    assert content_digest(tmp_path, "absent") == (None, None)
    assert content_digest(tmp_path, "lien")[1] == len(b"link fichier")
    for path, problem in [
        ("/etc/passwd", "hors de la copie"),
        ("../x", "hors de la copie"),
        ("lien/x", "dossier attendu"),
        ("tube", "fichier spécial"),
    ]:
        with pytest.raises(SvnError, match=problem):
            content_digest(tmp_path, path)


def test_diffs_round_trip_and_refusals() -> None:
    payload = {"merges": [{"diff_sha256": _digest(b"d"), "files": [{}, {}]}]}
    stored = pack([Shown(b"d", [1, None])])
    assert unpack(stored, payload) == [Shown(b"d", [1, None])]
    good = {"diff": base64.b64encode(b"d").decode(), "sizes": [1, None]}
    for value, problem in [
        (b"{", "JSON illisible"),
        (canonical_bytes({}), "liste attendue"),
        (canonical_bytes([]), "un diff par dépôt"),
        (canonical_bytes([[]]), "forme inattendue"),
        (canonical_bytes([good | {"sizes": [1]}]), "une taille par fichier"),
        (canonical_bytes([good | {"sizes": [1, "2"]}]), "une taille par fichier"),
        (canonical_bytes([good | {"diff": "!"}]), "base64 illisible"),
        (canonical_bytes([good | {"diff": "ZQ=="}]), "empreinte différente"),
    ]:
        with pytest.raises(DiffsError, match=problem):
            unpack(value, payload)
    with pytest.raises(DiffsError, match="une taille par fichier"):
        unpack(stored, {"merges": ["x"]})


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Svn:
    """Svn whose answers are given by the test."""

    def __init__(self, home: Path, answers: dict[str, Answer], error=None) -> None:
        self.home = home
        self.answers = answers
        self.error = error

    async def call(self, *arguments: str, cwd: Path | None = None) -> Answer:
        return self.answers[arguments[0]]

    async def run_bytes(self, *arguments: str, cwd: Path | None = None) -> bytes:
        return self.answers[arguments[0]].output

    async def changed_revision(self, url: str) -> int:
        raise self.error


def test_merge_failed_without_conflict(tmp_path: Path) -> None:
    status = _status(_entry("a", item="modified", props="none"))
    answers = {
        "merge": Answer(1, b"", frozenset({"E195016"})),
        "status": Answer(0, status, frozenset()),
    }
    workspace = Workspace(_Svn(tmp_path, answers))  # type: ignore[arg-type] -- svn simulé
    with pytest.raises(SvnError, match="svn merge a échoué") as failed:
        asyncio.run(_merged(workspace, tmp_path, "svn://h/r/b@2", "playbooks"))
    assert failed.value.codes == {"E195016"}


def test_branch_revision_other_error(tmp_path: Path) -> None:
    error = SvnError("svn info a échoué", frozenset({"E170013"}))
    workspace = Workspace(_Svn(tmp_path, {}, error))  # type: ignore[arg-type] -- svn simulé
    with pytest.raises(SvnError) as failed:
        asyncio.run(_branch_revision(workspace, "svn://h/r/b", 2))
    assert failed.value is error


def _repository(tmp_path: Path, name: str) -> tuple[Repository, str]:
    root = tmp_path / name
    subprocess.run(["svnadmin", "create", str(root)], check=True)
    url = f"file://{root}"
    subprocess.run([SVN, "mkdir", "-q", "-m", "i", f"{url}/trunk"], check=True)
    return Repository("playbooks", url, "trunk"), url


def test_r_mrg_8_copy_made_again_when_unusable(tmp_path: Path) -> None:
    config = SvnConfig(Path(SVN), "ssh", 60, 1024, 10)
    workspace = Workspace(Svn(config, tmp_path / "home"))
    first, _ = _repository(tmp_path, "un")
    other, _ = _repository(tmp_path, "deux")

    async def scenario() -> list[str]:
        async with workspace.holding(["playbooks", "playbooks"]):
            folder = await workspace.ready(first, 1)
            (folder / "parasite").write_text("x", encoding="utf-8")
            await workspace.ready(first, 1)
            seen = [str(path.name) for path in folder.iterdir()]
            await workspace.ready(other, 1)  # another trunk: made again
            url = await workspace.svn.run("info", "--show-item", "url", ".", cwd=folder)
            (folder / ".svn" / "wc.db").write_bytes(b"pas une base")
            await workspace.ready(other, 1)  # unreadable: made again
            return [*seen, url.strip()]

    seen = asyncio.run(scenario())
    assert seen == [".svn", f"{other.url}/trunk"]


def test_r_rec_3_find_commit_edges(tmp_path: Path) -> None:
    config = SvnConfig(Path(SVN), "ssh", 60, 1024, 10)
    svn = Svn(config, tmp_path / "home")
    repository, _url = _repository(tmp_path, "un")
    absent = Repository("playbooks", f"file://{tmp_path}/absent", "trunk")

    async def scenario() -> tuple[object, ...]:
        after_head = await find_commit(svn, repository, 1, "id")
        searched = await search_commit(svn, absent, 0, "id", 0.05)
        with pytest.raises(SvnError):
            await find_commit(svn, absent, 0, "id")
        return after_head, searched

    assert asyncio.run(scenario()) == (None, None)
