"""Fixtures of the CLI tests: a real svn meta-repository, fake programs (§11)."""

import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from cli_support import SVN, FakeMcp, Fakes, Meta, svn
from click.testing import CliRunner, Result

from angel_cli.main import cli


@pytest.fixture
def fakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fakes:
    """Fake ken, semacli and code-server, found first as if in the venv (R-CLI-11)."""
    folder = tmp_path / "bin"
    folder.mkdir()
    made = Fakes(folder)
    for name in ["ken", "semacli", "code-server"]:
        made.add(name)
    monkeypatch.setattr(sys, "executable", str(folder / "python"))
    monkeypatch.setenv("ANGEL_TEST_LOG", str(made.log))
    monkeypatch.setenv("ANGEL_TEST_DIR", str(folder))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    return made


@pytest.fixture(scope="session")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A repository with trunk and branches, made once."""
    if SVN is None:
        pytest.fail("svn est nécessaire aux tests du CLI (§11)")
    repository = tmp_path_factory.mktemp("template") / "repository"
    subprocess.run(["svnadmin", "create", str(repository)], check=True)
    url = repository.as_uri()
    svn("mkdir", "-m", "init", f"{url}/trunk", f"{url}/branches")
    return repository


@pytest.fixture
def meta(
    template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Meta]:
    """A checked out meta-repository with a trunk, the current folder."""
    repository = tmp_path / "repository"
    shutil.copytree(template, repository)
    url = repository.as_uri()
    root = tmp_path / "meta"
    svn("checkout", f"{url}/trunk", str(root))
    monkeypatch.chdir(root)
    yield Meta(root, url)


@pytest.fixture
def run() -> Callable[..., Result]:
    """Run ``angel ARGS`` as a user would."""

    def invoke(*args: str) -> Result:
        return CliRunner().invoke(cli, list(args))

    return invoke


@pytest.fixture
def fake_mcp() -> Iterator[FakeMcp]:
    """A fake angel-mcp, serving until the test ends."""
    made = FakeMcp()
    thread = threading.Thread(target=made.server.serve_forever, daemon=True)
    thread.start()
    yield made
    made.server.shutdown()
    made.server.server_close()
