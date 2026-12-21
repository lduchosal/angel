"""``angel publish`` and ``angel cloture`` (§7, §8): T-PUB, T-CLO, T-CLI-3 to 5."""

import json
from pathlib import Path

import pytest
from cli_support import Fakes, Meta, svn

from angel_cli.cloture import DETAIL, description
from angel_cli.main import cloture

CONFIG = """
[repositories]
externals = []

[update]
self_update = ["semacli"]

[publish]
paths = ["wiki"]
deploy = ["semacli", "run", "wiki"]
"""
TASK = {"id": 7, "title": "Corriger la sauvegarde", "description": "Origine."}


@pytest.fixture
def wiki(meta: Meta, fakes: Fakes) -> Meta:
    """A meta-repository with a committed wiki and a modified file elsewhere."""
    meta.write(CONFIG)
    (meta.root / "wiki").mkdir()
    (meta.root / "wiki" / "a.html").write_text("a", encoding="utf-8")
    (meta.root / "wiki" / "b.html").write_text("b", encoding="utf-8")
    (meta.root / "autre.txt").write_text("v1", encoding="utf-8")
    svn("add", "--", "wiki", "autre.txt", "angel.toml", cwd=meta.root)
    svn("commit", "-m", "base", cwd=meta.root)
    (meta.root / "autre.txt").write_text("autre session", encoding="utf-8")
    fakes.answer("ken", json.dumps(TASK))
    return meta


def _committed(meta: Meta) -> str:
    return svn("log", "-v", "-l", "1", meta.url)


def test_t_pub_1_pages_added_and_removed(wiki: Meta, fakes: Fakes, run) -> None:
    """R-PUB-1."""
    (wiki.root / "wiki" / "a.html").unlink()
    (wiki.root / "wiki" / "c.html").write_text("c", encoding="utf-8")
    result = run("publish")
    assert result.exit_code == 0, result.output
    log = _committed(wiki)
    assert "D /trunk/wiki/a.html" in log
    assert "A /trunk/wiki/c.html" in log
    assert svn("cat", f"{wiki.url}/trunk/autre.txt") == "v1"
    assert wiki.status() == "M       autre.txt\n"
    assert fakes.calls() == [
        "ken wiki groom",
        "ken wiki sync",
        "ken wiki build",
        "semacli run wiki",
    ]


def test_t_pub_1_nothing_to_commit(wiki: Meta, fakes: Fakes, run) -> None:
    """R-PUB-3."""
    result = run("publish")
    assert result.exit_code == 0, result.output
    assert "wiki : rien à committer" in result.output
    assert fakes.calls()[-1] == "semacli run wiki"


@pytest.mark.parametrize("failing", ["groom", "sync", "build", "commit"])
def test_t_pub_2_no_deployment_after_a_failure(
    wiki: Meta, fakes: Fakes, run, failing: str
) -> None:
    """R-PUB-2."""
    (wiki.root / "wiki" / "c.html").write_text("c", encoding="utf-8")
    if failing == "commit":
        hook = wiki.root.parent / "repository" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    else:
        fakes.fail(f"ken wiki {failing}")
    result = run("publish")
    assert result.exit_code == 1
    assert fakes.calls("semacli") == []


def test_publish_dry_run(wiki: Meta, fakes: Fakes, run) -> None:
    """R-CLI-16."""
    result = run("publish", "--dry-run")
    assert result.exit_code == 0
    assert "à faire : semacli run wiki" in result.output
    assert fakes.calls() == []


def _cloture(run, *more: str):
    return run(
        "cloture", "7", "--tldr", "Sauvegarde corrigée", "--section", "Ops", *more
    )


def test_cloture_complete(wiki: Meta, fakes: Fakes, run, tmp_path: Path) -> None:
    (wiki.root / "wiki" / "c.html").write_text("c", encoding="utf-8")
    svn("add", "--", "wiki/c.html", cwd=wiki.root)
    result = _cloture(run, "--commit", "wiki", "--allow-pending")
    assert result.exit_code == 0, result.output
    log = svn("log", "-l", "1", wiki.url)
    assert "Corriger la sauvegarde (ken #7)" in log
    calls = fakes.calls()
    assert calls[0] == "ken show 7 --json"
    assert calls[1].startswith("ken update 7 --desc-file ")
    assert calls[2:] == [
        "ken wiki groom 7 Ops",
        "ken done 7",
        "ken wiki groom",
        "ken wiki sync",
        "ken wiki build",
        "semacli run wiki",
        "semacli self-update",
    ]
    assert wiki.status() == "M       autre.txt\n"


def test_t_cli_3_other_session_never_committed(wiki: Meta, fakes: Fakes, run) -> None:
    """R-CLI-13."""
    (wiki.root / "wiki" / "c.html").write_text("c", encoding="utf-8")
    result = _cloture(run, "--commit", "wiki", "-m", "message", "--no-publish")
    assert result.exit_code == 1
    assert "modifications en attente" in result.output
    assert "autre.txt" in result.output
    assert "laissée ouverte" in result.output
    assert svn("cat", f"{wiki.url}/trunk/autre.txt") == "v1"
    assert "ken done 7" not in fakes.calls()


@pytest.mark.parametrize("failing", ["commit", "contrôle", "show", "update", "groom"])
def test_t_clo_1_ken_done_never_called(
    wiki: Meta, fakes: Fakes, run, failing: str
) -> None:
    """R-CLO-1."""
    more = ["--allow-pending"]
    if failing == "commit":
        more += ["--commit", "absent.txt"]
    elif failing == "contrôle":
        more = []
    elif failing == "show":
        fakes.fail("ken show")
    elif failing == "update":
        fakes.fail("ken update")
    else:
        fakes.fail("ken wiki groom 7")
    result = _cloture(run, *more)
    assert result.exit_code == 1, result.output
    assert "tâche #7 laissée ouverte" in result.output
    assert "ken done 7" not in fakes.calls()


def test_r_clo_2_after_done_the_next_steps_still_run(
    wiki: Meta, fakes: Fakes, run
) -> None:
    fakes.answer("semacli", json.dumps(TASK), code=1)
    result = _cloture(run, "--allow-pending")
    assert result.exit_code == 1
    assert "ken done 7" in fakes.calls()
    assert "semacli self-update" in fakes.calls()
    assert "tâche #7 fermée" in result.output
    assert "relancer angel publish" in result.output


def test_t_clo_2_run_again_without_duplicate(tmp_path: Path) -> None:
    """R-CLO-3."""
    once = description("Origine.", "premier", "Détail.")
    twice = description(once, "second", "Détail.")
    assert twice == f"**TL;DR** — second\n\nOrigine.\n\n{DETAIL}\n---\n\nDétail."
    assert description(twice, "trois", None) == "**TL;DR** — trois\n\nOrigine."
    assert description("", "seul", None) == "**TL;DR** — seul"


def test_t_clo_2_through_the_command(
    wiki: Meta, fakes: Fakes, run, tmp_path: Path
) -> None:
    """R-CLO-3."""
    detail = tmp_path / "detail.md"
    detail.write_text("Détail.", encoding="utf-8")
    result = _cloture(
        run, "--allow-pending", "--no-publish", "--detail-file", str(detail)
    )
    assert result.exit_code == 0, result.output
    assert fakes.described("ken") == description(
        "Origine.", "Sauvegarde corrigée", "Détail."
    )
    missing = _cloture(run, "--detail-file", str(tmp_path / "absent.md"))
    assert missing.exit_code == 2


def test_t_cli_4_cloture_dry_run_writes_nothing(wiki: Meta, fakes: Fakes, run) -> None:
    """R-CLI-16."""
    before = wiki.status()
    result = _cloture(run, "--commit", "wiki", "--dry-run")
    assert result.exit_code == 0, result.output
    assert "à faire : 5. fin" in result.output
    assert fakes.calls() == []
    assert wiki.status() == before
    assert "base" in _committed(wiki)


@pytest.mark.parametrize(
    "command", [["publish"], ["cloture", "7", "--tldr", "t", "--section", "s"]]
)
def test_t_cli_5_agent_account_refused(
    wiki: Meta, fakes: Fakes, run, tmp_path: Path, command: list[str]
) -> None:
    """R-CLI-19, R-CLI-20."""
    token = tmp_path / "token"
    token.write_text("jeton", encoding="utf-8")
    with (wiki.root / "angel.toml").open("a", encoding="utf-8") as config:
        config.write(f'\n[mcp]\ntoken_file = "{token}"\n')
    before = wiki.status()
    result = run(*command)
    assert result.exit_code == 2
    assert "compte d'agent" in result.output
    assert fakes.calls() == []
    assert wiki.status() == before
    assert run(*command, "--dry-run").exit_code == 0


def test_r_clo_4_help_says_human_only(run) -> None:
    assert "demande d'un humain" in (cloture.help or "")
    assert "demande d'un humain" in run("cloture", "--help").output
