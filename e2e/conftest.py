"""Fixtures of the browser tests: a short private folder, a configuration, Chromium."""

import grp
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from browser_support import RP_ID, Tls, certificate
from playwright.sync_api import Browser, sync_playwright
from service_support import base_data, secret_files
from svn_support import Served, serving_svn, standard


@pytest.fixture
def run_dir() -> Iterator[Path]:
    """A short private folder: a socket path holds about 100 bytes at most."""
    path = Path(tempfile.mkdtemp(prefix="angel-e2e-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def data(tmp_path: Path, run_dir: Path) -> dict[str, Any]:
    """The configuration of the service, its sockets in ``run_dir``."""
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    group = grp.getgrgid(os.getgid()).gr_name
    made = base_data(group, secret_files(tmp_path), state)
    made["server"]["agent_socket"] = str(run_dir / "agent.sock")
    made["server"]["human_socket"] = str(run_dir / "human.sock")
    made["semaphore"]["poll_interval_seconds"] = 1
    return made


@pytest.fixture
def served(tmp_path: Path) -> Iterator[Served]:
    """Repository playbooks on svnserve: trunk filled, branch of task 1400."""
    with serving_svn(tmp_path) as made:
        standard(made)
        yield made


@pytest.fixture(scope="session")
def tls(tmp_path_factory: pytest.TempPathFactory) -> Tls:
    """The certificate of the front, the same for every test."""
    return certificate(tmp_path_factory.mktemp("tls"))


@pytest.fixture(scope="session")
def browser(tls: Tls) -> Iterator[Browser]:
    """Chromium without window: approve.example.org is 127.0.0.1, its key trusted."""
    with sync_playwright() as playwright:
        launched = playwright.chromium.launch(
            args=[
                f"--host-resolver-rules=MAP {RP_ID} 127.0.0.1",
                f"--ignore-certificate-errors-spki-list={tls.spki_sha256}",
            ]
        )
        yield launched
        launched.close()
