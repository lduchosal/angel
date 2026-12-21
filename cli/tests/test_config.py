"""angel.toml and the common rules (specification-cli.md §3, §4): T-CLI-1, T-CLI-2."""

import io
import re
import sys
from pathlib import Path

import pytest
from cli_support import Fakes, svn

from angel_cli.config import CONFIG_NAME, find_root, load
from angel_cli.errors import StepError, UsageError
from angel_cli.ken import Ken, task_id
from angel_cli.process import Runner, colored
from angel_cli.svn import Svn, parse_xml, peg

FULL = """
[repositories]
externals = ["playbooks", "monitoring"]

[update]
self_update = ["ken", "semacli"]
vsix_dir = "vscode"
editors = ["code-server", "code"]

[[update.extensions]]
id = "example.semacli-vscode"
github = "example/semacli"

[publish]
paths = ["wiki", "wiki-html"]
deploy = ["semacli", "run", "wiki", "--limit", "web1"]

[work]
directory = "~/work"
agent = ""
trunk = "trunk"
branches = "branches"
root_name = "meta"

[ping]
inventory = "playbooks/hosts"
group_pattern = "^update_(\\\\d+)$"
dns_suffixes = ["lan.example.org", "dmz.example.org", ""]

[mcp]
url = "http://127.0.0.1:8750"
token_file = ""
"""


def _write(folder: Path, text: str) -> Path:
    (folder / CONFIG_NAME).write_text(text, encoding="utf-8")
    return folder


def test_complete_configuration(tmp_path: Path) -> None:
    config = load(_write(tmp_path, FULL))
    assert config.externals == ("playbooks", "monitoring")
    assert config.update is not None
    assert config.update.extensions[0].github == "example/semacli"
    assert config.publish is not None
    assert config.publish.deploy[:2] == ("semacli", "run")
    assert config.work is not None
    assert config.work.directory == Path("~/work").expanduser()
    assert config.ping is not None
    assert config.ping.group_pattern.fullmatch("update_3") is not None
    assert config.mcp is not None


def test_t_cli_2_root_found_from_a_subfolder(tmp_path: Path) -> None:
    """R-CLI-5."""
    _write(tmp_path, "")
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    assert find_root(deep) == tmp_path


def test_t_cli_2_from_a_subfolder_through_the_command(
    meta, fakes, run, monkeypatch
) -> None:
    """R-CLI-5."""
    meta.write('[update]\nself_update = ["ken"]\n')
    deep = meta.root / "sous" / "dossier"
    deep.mkdir(parents=True)
    monkeypatch.chdir(deep)
    result = run("update")
    assert result.exit_code == 0, result.output
    assert fakes.calls() == ["ken self-update"]


def test_t_cli_1_configuration_missing(tmp_path: Path, monkeypatch, run) -> None:
    """R-CLI-5, R-CLI-14 : code 2."""
    monkeypatch.chdir(tmp_path)
    result = run("update")
    assert result.exit_code == 2
    assert f"{CONFIG_NAME} introuvable" in result.output
    with pytest.raises(UsageError, match="introuvable"):
        find_root(tmp_path)


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("[update]\nextra = 1\n", "update.extra : clé inconnue"),
        ("[autre]\n", "angel.toml.autre : clé inconnue"),
        ("[update]\nvsix_dir = 3\n", "update.vsix_dir : texte attendu"),
        ("[update]\nvsix_dir = '../x'\n", "update.vsix_dir : forme attendue"),
        ("[update]\neditors = 'code'\n", "update.editors : liste de textes attendue"),
        ("[update]\nself_update = ['a/b']\n", "update.self_update : nom invalide"),
        ("[update]\nself_update = ['..']\n", "update.self_update : nom invalide"),
        ("[update]\nextensions = 3\n", "update.extensions : liste de tables attendue"),
        ("[update]\nextensions = [3]\n", "update.extensions[0] : table attendue"),
        (
            "[[update.extensions]]\nid = 'x'\ngithub = 'a/b'\n",
            "update.extensions[0].id",
        ),
        (
            "[[update.extensions]]\nid = 'a.b'\ngithub = 'a/b'\nz = 1\n",
            "z : clé inconnue",
        ),
        ("[publish]\npaths = []\n", "publish.deploy : commande attendue"),
        ("[work]\nagent = 'Agent A'\n", "work.agent : forme attendue"),
        ("[ping]\ngroup_pattern = '('\n", "ping.group_pattern : expression régulière"),
        ("[ping]\ngroup_pattern = 'x'\n", "ping.group_pattern : un seul groupe"),
        ("[mcp]\nport = 1\n", "mcp.port : clé inconnue"),
        (
            "[repositories]\nexternals = [1]\n",
            "repositories.externals : liste de textes",
        ),
        ("[repositories]\nother = 1\n", "repositories.other : clé inconnue"),
        ("update = 3\n", "update : table attendue"),
        ("[update\n", "illisible"),
    ],
)
def test_t_cli_1_key_unknown_or_invalid(tmp_path: Path, text: str, named: str) -> None:
    """R-CLI-6."""
    root = _write(tmp_path, text)
    with pytest.raises(UsageError, match=re.escape(named)):
        load(root)


def test_t_cli_1_section_missing(meta, fakes, run) -> None:
    """R-CLI-7, R-CLI-14 : code 2."""
    meta.write("[repositories]\nexternals = []\n")
    result = run("update")
    assert result.exit_code == 2
    assert "section [update] absente" in result.output
    assert fakes.calls() == []


def test_r_cli_11_tool_from_the_venv_then_path(fakes: Fakes, monkeypatch) -> None:
    assert Runner.tool("ken") == str(fakes.folder / "ken")
    monkeypatch.setattr(sys, "executable", "/nonexistent/python")
    monkeypatch.setenv("PATH", str(fakes.folder))
    assert Runner.tool("semacli") == str(fakes.folder / "semacli")
    with pytest.raises(StepError, match="introuvable"):
        Runner.tool("absent")


def test_r_cli_10_shown_before_run_and_failure(fakes: Fakes) -> None:
    shown: list[str] = []
    runner = Runner(shown.append)
    runner.run(["ken", "wiki", "a b"], show=True)
    assert shown == ["$ ken wiki 'a b'"]
    assert fakes.calls() == ["ken wiki a b"]
    fakes.answer("ken", "détail\n", code=4)
    with pytest.raises(StepError, match="ken a échoué \\(code 4\\)"):
        runner.run(["ken", "show", "1"])
    assert runner.run(["ken", "show", "1"], check=False).returncode == 4


def test_r_cli_10_program_that_cannot_start(fakes: Fakes) -> None:
    (fakes.folder / "ken").write_text("pas un programme", encoding="utf-8")
    with pytest.raises(StepError, match="n'a pas pu démarrer"):
        Runner().run(["ken"])


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_r_cli_15_colors_on_a_terminal_without_no_color(monkeypatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert colored("ok", "ok", stream=io.StringIO()) == "ok"
    assert colored("ok", "ok", stream=_Terminal()) != "ok"
    monkeypatch.setenv("NO_COLOR", "")
    assert colored("ok", "ok", stream=_Terminal()) == "ok"


def test_r_cli_12_svn_options_and_peg(meta, fakes) -> None:
    assert peg("a@b") == "a@b@"
    assert peg(Path("plain")) == "plain"
    client = Svn(Runner())
    assert client.runner.env["LC_ALL"] == "C.UTF-8"
    assert client.url(meta.root) == f"{meta.url}/trunk"
    assert client.url(meta.root.parent) is None
    assert client.exists(f"{meta.url}/branches")
    assert not client.exists(f"{meta.url}/absent")
    (meta.root / "x@1.txt").write_text("x", encoding="utf-8")
    client.call("add", "--", peg(meta.root / "x@1.txt"))
    assert [c.item for c in client.status(meta.root)] == ["added"]


def test_r_cli_12_xml_without_dtd() -> None:
    assert parse_xml("<a><b>c</b></a>").findtext("b") == "c"
    with pytest.raises(StepError, match="DTD"):
        parse_xml('<!DOCTYPE a [<!ENTITY e "x">]><a>&e;</a>')
    with pytest.raises(StepError, match="illisible"):
        parse_xml("<a>")


def test_r_cli_13_commit_needs_explicit_paths(meta) -> None:
    client = Svn(Runner())
    with pytest.raises(UsageError, match="R-CLI-13"):
        client.commit([], "m", meta.root)
    svn("status", cwd=meta.root)


def test_ken_calls(fakes: Fakes, tmp_path: Path) -> None:
    ken = Ken(Runner(lambda _line: None))
    fakes.answer("ken", '{"id": 42, "title": "t"}')
    assert ken.add("Titre", tmp_path / "d.md") == "42"
    assert ken.show("42") == {"id": 42, "title": "t"}
    ken.update("42", status="doing", desc_file=tmp_path / "d.md")
    ken.done("42")
    ken.wiki("build")
    assert fakes.calls() == [
        f"ken add Titre --status todo --desc-file {tmp_path / 'd.md'} --json",
        "ken show 42 --json",
        f"ken update 42 --status doing --desc-file {tmp_path / 'd.md'}",
        "ken done 42",
        "ken wiki build",
    ]
    fakes.answer("ken", "[1]")
    with pytest.raises(StepError, match="illisible"):
        ken.show("1")
    fakes.answer("ken", '{"id": true}')
    with pytest.raises(StepError, match="identifiant"):
        ken.add("t", None)
    with pytest.raises(UsageError, match="invalide"):
        task_id("12a")
