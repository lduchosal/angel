"""The svn command against a real repository served by svnserve (§3.1, §15)."""

import asyncio
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

from angel_service.config.model import Repository, SvnConfig
from angel_service.sources.svn import Svn, SvnError

# Missing svn is a failure, not a skipped check (doc/quality.md).
SVN = shutil.which("svn") or "svn"
HOME = Path(tempfile.mkdtemp(prefix="angel-svn-"))


def _config(binary: str, timeout: int = 30) -> SvnConfig:
    return SvnConfig(
        binary=Path(binary),
        ssh_command="/usr/bin/ssh -o BatchMode=yes",
        timeout_seconds=timeout,
        max_diff_bytes=2097152,
        max_changed_files=2000,
    )


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def served(tmp_path: Path):
    """A repository playbooks with trunk and branches, served on svn://."""
    root = tmp_path / "svnroot"
    root.mkdir()
    subprocess.run(["svnadmin", "create", str(root / "playbooks")], check=True)
    local = f"file://{root}/playbooks"
    subprocess.run(
        [SVN, "mkdir", "-q", "-m", "init", f"{local}/trunk", f"{local}/branches"],
        check=True,
    )
    port = _free_port()
    server = subprocess.Popen(
        [
            "svnserve",
            "--foreground",
            "-d",
            "-r",
            str(root),
            "--listen-host",
            "127.0.0.1",
            "--listen-port",
            str(port),
        ]
    )
    deadline = time.monotonic() + 10
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            assert time.monotonic() < deadline
            time.sleep(0.05)
    yield local, Repository("playbooks", f"svn://127.0.0.1:{port}/playbooks", "trunk")
    server.terminate()
    server.wait()


def _revision(config: SvnConfig, repository: Repository) -> int:
    return asyncio.run(Svn(config, HOME).last_changed_revision(repository))


def test_last_changed_revision_of_trunk(served) -> None:
    local, repository = served
    assert _revision(_config(SVN), repository) == 1
    subprocess.run([SVN, "mkdir", "-q", "-m", "r2", f"{local}/trunk/roles"], check=True)
    subprocess.run([SVN, "mkdir", "-q", "-m", "r3", f"{local}/branches/a"], check=True)
    assert _revision(_config(SVN), repository) == 2


def test_svn_error_without_detail(served) -> None:
    _local, repository = served
    missing = Repository("playbooks", repository.url, "absent")
    config = _config(SVN)
    with pytest.raises(SvnError) as caught:
        _revision(config, missing)
    assert (caught.value.code, caught.value.message) == (
        "svn_error",
        "svn info a échoué",
    )


def _script(tmp_path: Path, body: str) -> str:
    path = tmp_path / "svn"
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_svn_cannot_start(tmp_path: Path) -> None:
    repository = Repository("playbooks", "svn://127.0.0.1:1/playbooks", "trunk")
    config = _config(str(tmp_path / "absent"))
    with pytest.raises(SvnError, match="ne peut pas être lancé"):
        _revision(config, repository)


def test_svn_timeout(tmp_path: Path) -> None:
    repository = Repository("playbooks", "svn://127.0.0.1:1/playbooks", "trunk")
    config = _config(_script(tmp_path, "exec sleep 10"), timeout=1)
    with pytest.raises(SvnError, match="délai dépassé"):
        _revision(config, repository)


def test_svn_unreadable_revision(tmp_path: Path) -> None:
    repository = Repository("playbooks", "svn://127.0.0.1:1/playbooks", "trunk")
    config = _config(_script(tmp_path, "echo abc"))
    with pytest.raises(SvnError, match="révision illisible"):
        _revision(config, repository)


def test_svn_environment_and_arguments(tmp_path: Path, monkeypatch) -> None:
    """R-MRG-3: non-interactive, own configuration folder, minimal UTF-8 environment."""
    monkeypatch.setenv("SVN_EDITOR", "vi")
    monkeypatch.delenv("HOME", raising=False)
    seen = tmp_path / "seen"
    body = f'echo "$SVN_SSH|$LC_ALL|$SVN_EDITOR|$HOME|$*" > {seen}\necho 7'
    repository = Repository(
        "playbooks", "svn+ssh://svn@svn.example.org/playbooks", "trunk"
    )
    assert _revision(_config(_script(tmp_path, body)), repository) == 7
    assert seen.read_text(encoding="utf-8").strip() == (
        f"/usr/bin/ssh -o BatchMode=yes|C.UTF-8|||--non-interactive --config-dir"
        f" {HOME}/config info --show-item last-changed-revision"
        " svn+ssh://svn@svn.example.org/playbooks/trunk"
    )


def test_svn_killed_when_cancelled(tmp_path: Path) -> None:
    repository = Repository("playbooks", "svn://127.0.0.1:1/playbooks", "trunk")
    pid_file = tmp_path / "pid"
    config = _config(_script(tmp_path, f"echo $$ > {pid_file}\nexec sleep 30"))

    async def scenario() -> None:
        task = asyncio.create_task(
            Svn(config, tmp_path / "home").last_changed_revision(repository)
        )
        while not pid_file.exists() or not pid_file.read_text(encoding="utf-8"):
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    pid = int(pid_file.read_text(encoding="utf-8"))
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
