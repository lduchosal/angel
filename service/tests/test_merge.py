"""Preparation of a merge against a real repository (§7.1 to §7.3, T-MRG)."""

import hashlib
from pathlib import Path

import pytest
from agent_support import serving
from svn_support import BRANCH, SVN, Served, put, serving_svn

from angel_service.merge.diffs import unpack
from angel_service.signature.canonical import load_canonical
from angel_service.storage.runs import read_diffs

TRUNK_FILES = {"a.txt": "un\n", "é t.txt": "garder\n", "bin.dat": b"\x00\x01"}


@pytest.fixture
def served(tmp_path: Path):
    with serving_svn(tmp_path) as served:

        def base(copy: Path) -> None:
            for path, content in TRUNK_FILES.items():
                put(copy, path, content)
            served.svn("add", "-q", "--force", ".", cwd=copy)
            served.svn(
                "propset",
                "-q",
                "svn:mime-type",
                "application/octet-stream",
                "bin.dat",
                cwd=copy,
            )

        served.change("trunk", base)
        served.branch()
        yield served


@pytest.fixture
def api(data, write, state_dir, served: Served):
    data["svn"]["binary"] = SVN
    data["repositories"] = [{"name": "playbooks", "url": served.url, "trunk": "trunk"}]
    with serving(write(data), state_dir, real_svn=True, deposit_wait=30) as api:
        yield api


def _deposit(api, revision: int, message: str = "web: corrige le vhost", **merge):
    body = {
        "kind": "merge",
        "agent": "agent-a",
        "task": "1400",
        "reason": "Fusionner la correction",
        "merge": {
            "message": message,
            "merges": [{"repo": "playbooks", "revision": revision}],
        }
        | merge,
    }
    return api.client.post("/v1/requests", json=body)


def _payload(api, request_id: str) -> dict:
    request = api.db(api.side.store.get, request_id)
    return load_canonical(request.payload)


def _on_branch(served: Served, edit) -> int:
    def changed(copy: Path) -> None:
        edit(copy)
        served.svn("add", "-q", "--force", ".", cwd=copy)

    return served.change(BRANCH, changed)


def _sha(content: bytes | str) -> str:
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def test_r_mrg_9_payload_of_a_merge(api, served: Served) -> None:
    def edit(copy: Path) -> None:
        put(copy, "a.txt", "un\ndeux\n")
        put(copy, "bin.dat", b"\x00\x02")
        put(copy, "dossier/nouveau.txt", "neuf\n")
        served.svn("rm", "-q", "é t.txt", cwd=copy)
        served.svn("copy", "-q", "a.txt", "copie.txt", cwd=copy)
        (copy / "lien").symlink_to("a.txt")
        served.svn("propset", "-q", "svn:executable", "*", "a.txt", cwd=copy)
        served.svn(
            "propset", "-q", "svn:externals", "x https://example.org/x", ".", cwd=copy
        )

    revision = _on_branch(served, edit)
    response = _deposit(api, revision)
    assert response.status_code == 201, response.text
    request_id = response.json()["id"]
    payload = _payload(api, request_id)
    assert payload["kind"] == "merge" and payload["message"] == "web: corrige le vhost"
    assert (payload["version"], payload["agent"], payload["task"]) == (
        1,
        "agent-a",
        "1400",
    )
    (part,) = payload["merges"]
    assert part["repo"] == "playbooks" and part["branch"] == BRANCH
    assert part["branch_revision"] == revision
    assert part["trunk_revision"] == served.last("trunk")
    files = {item["path"]: item for item in part["files"]}
    paths = [item["path"] for item in part["files"]]
    assert paths == sorted(paths, key=lambda path: path.encode("utf-8"))
    assert set(files) == {
        ".",
        "a.txt",
        "bin.dat",
        "copie.txt",
        "dossier",
        "dossier/nouveau.txt",
        "lien",
        "é t.txt",
    }
    assert files["."] == {
        "path": ".",
        "action": "property",
        "properties_changed": True,
        "binary": False,
        "copied_from": None,
        "sha256": None,
    }
    assert files["a.txt"]["action"] == "modified"
    assert files["a.txt"]["properties_changed"] is True
    assert files["a.txt"]["sha256"] == _sha("un\ndeux\n")
    assert files["bin.dat"]["binary"] is True
    assert files["bin.dat"]["sha256"] == _sha(b"\x00\x02")
    assert files["é t.txt"] == {
        "path": "é t.txt",
        "action": "deleted",
        "properties_changed": False,
        "binary": False,
        "copied_from": None,
        "sha256": None,
    }
    assert files["copie.txt"]["action"] == "added"
    assert files["copie.txt"]["copied_from"] == f"/{BRANCH}/copie.txt@{revision}"
    assert files["dossier"]["sha256"] is None
    assert files["lien"]["sha256"] == _sha("link a.txt")
    stored = api.db(read_diffs, api.side.worker.connection, request_id)
    (shown,) = unpack(stored, payload)
    assert hashlib.sha256(shown.diff).hexdigest() == part["diff_sha256"]
    assert b"+deux" in shown.diff and b"svn:externals" in shown.diff
    assert b"/tmp" not in shown.diff and str(served.root).encode() not in shown.diff
    assert shown.sizes[paths.index("bin.dat")] == 2


def test_t_mrg_6_awkward_names(api, served: Served) -> None:
    names = ["avec espace.txt", "accentué.txt", "a@b.txt", "-tiret.txt"]

    def edit(copy: Path) -> None:
        for name in names:
            put(copy, name, name)
        served.svn("add", "-q", "--force", ".", cwd=copy)
        served.svn("copy", "-q", "--", "./-tiret.txt@", "./-copie@1.txt@", cwd=copy)

    revision = _on_branch(served, edit)
    response = _deposit(api, revision)
    assert response.status_code == 201, response.text
    (part,) = _payload(api, response.json()["id"])["merges"]
    files = {item["path"]: item for item in part["files"]}
    for name in names:
        assert files[name]["sha256"] == _sha(name)
    # A merge adds a path as a copy of the branch, whatever its history there.
    source = f"/{BRANCH}/-copie@1.txt@{revision}"
    assert files["-copie@1.txt"]["copied_from"] == source


def test_t_mrg_1_text_conflict(api, served: Served) -> None:
    served.change("trunk", lambda copy: put(copy, "a.txt", "trunk\n"))
    revision = _on_branch(served, lambda copy: put(copy, "a.txt", "branche\n"))
    response = _deposit(api, revision)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "merge_conflict"
    assert error["details"] == {"repo": "playbooks", "paths": ["a.txt"]}


def test_t_mrg_1_property_conflict(api, served: Served) -> None:
    def trunk(copy: Path) -> None:
        served.svn("propset", "-q", "couleur", "bleu", "a.txt", cwd=copy)

    def branch(copy: Path) -> None:
        served.svn("propset", "-q", "couleur", "rouge", "a.txt", cwd=copy)

    served.change("trunk", trunk)
    revision = _on_branch(served, branch)
    error = _deposit(api, revision).json()["error"]
    assert (error["code"], error["details"]["paths"]) == ("merge_conflict", ["a.txt"])


def test_t_mrg_1_tree_conflict(api, served: Served) -> None:
    served.change("trunk", lambda copy: served.svn("rm", "-q", "a.txt", cwd=copy))
    revision = _on_branch(served, lambda copy: put(copy, "a.txt", "branche\n"))
    error = _deposit(api, revision).json()["error"]
    assert (error["code"], error["details"]["paths"]) == ("merge_conflict", ["a.txt"])


def test_r_mrg_6_nothing_to_merge(api, served: Served) -> None:
    response = _deposit(api, served.last(BRANCH))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "nothing_to_merge"


def test_r_mrg_2_branch_moved(api, served: Served) -> None:
    revision = _on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    response = _deposit(api, revision - 1)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "branch_moved"
    assert error["details"] == {"revision": revision}


def test_r_mrg_1_branch_of_the_task(api, served: Served) -> None:
    body = {
        "kind": "merge",
        "agent": "agent-a",
        "task": "1401",
        "reason": "r",
        "merge": {"message": "m", "merges": [{"repo": "playbooks", "revision": 2}]},
    }
    response = api.client.post("/v1/requests", json=body)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "branch_not_found"


def test_t_mrg_8_second_merge_shows_only_new_changes(api, served: Served) -> None:
    _on_branch(served, lambda copy: put(copy, "a.txt", "un\ndeux\n"))

    def merge(copy: Path) -> None:
        served.svn("merge", "-q", f"{served.local}/{BRANCH}", ".", cwd=copy)

    served.change("trunk", merge)
    revision = _on_branch(served, lambda copy: put(copy, "b.txt", "corrigé\n"))
    response = _deposit(api, revision)
    assert response.status_code == 201, response.text
    (part,) = _payload(api, response.json()["id"])["merges"]
    assert [item["path"] for item in part["files"]] == [".", "b.txt"]


def test_r_mrg_7_diff_too_large(data, write, state_dir, served: Served) -> None:
    revision = _on_branch(served, lambda copy: put(copy, "a.txt", "x" * 2048))
    data["svn"] |= {"binary": SVN, "max_diff_bytes": 1024}
    data["repositories"] = [{"name": "playbooks", "url": served.url, "trunk": "trunk"}]
    with serving(write(data), state_dir, real_svn=True, deposit_wait=30) as api:
        response = _deposit(api, revision)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "diff_too_large"


def test_r_mrg_8_working_copy_reused(api, served: Served) -> None:
    first = _on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = _deposit(api, first).json()["id"]
    folder = Path(
        api.side.preparations._sources.workspace.folder(api.side.config.repositories[0])
    )
    (folder / "parasite.txt").write_text("x", encoding="utf-8")
    api.client.post(f"/v1/requests/{request_id}/cancel", params={"agent": "agent-a"})
    second = _on_branch(served, lambda copy: put(copy, "b.txt", "trois\n"))
    response = _deposit(api, second)
    assert response.status_code == 201, response.text
    (part,) = _payload(api, response.json()["id"])["merges"]
    assert [item["path"] for item in part["files"]] == [".", "a.txt", "b.txt"]


def test_signed_merge_never_sent_to_semaphore(api, served: Served) -> None:
    revision = _on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = _deposit(api, revision).json()["id"]
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert state["status"] == "failed"
    assert state["error"]["code"] == "svn_error"
    assert not [call for call in api.fake.calls if call[0] == "POST"]
