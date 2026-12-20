"""Shared fixtures of angel-mcp: a valid configuration, altered per test."""

import hashlib
import shutil
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import tomli_w
from mcp_support import TOKENS, Running, running


def digest(token: str) -> str:
    """The token_sha256 of a token."""
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def configuration(folder: Path) -> dict[str, Any]:
    """The configuration of the specification, with two agents."""
    return {
        "mcp": {
            "listen": "127.0.0.1:8750",
            "allowed_hosts": ["127.0.0.1:8750"],
            "service_socket": str(folder / "agent.sock"),
            "request_timeout_seconds": 55,
        },
        "agents": [
            {"name": name, "token_sha256": digest(token)}
            for name, token in TOKENS.items()
        ],
    }


def _short_folder() -> Path:
    """A short private folder: a socket path holds about 100 bytes at most."""
    return Path(tempfile.mkdtemp(prefix="angel-mcp-", dir="/tmp"))


@pytest.fixture
def run_dir() -> Iterator[Path]:
    """A short folder, removed after the test."""
    path = _short_folder()
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def data(run_dir: Path) -> dict[str, Any]:
    """The configuration, to alter."""
    return configuration(run_dir)


@pytest.fixture
def write(tmp_path: Path) -> Callable[[dict[str, Any]], Path]:
    """Write a configuration and return its path."""

    def _write(content: dict[str, Any]) -> Path:
        path = tmp_path / "angel-mcp.toml"
        path.write_text(tomli_w.dumps(content), encoding="utf-8")
        return path

    return _write


@pytest.fixture(scope="session")
def shared() -> Iterator[Running]:
    """One angel-mcp for the session, before a fake service."""
    folder = _short_folder()
    path = folder / "angel-mcp.toml"
    path.write_text(tomli_w.dumps(configuration(folder)), encoding="utf-8")
    with running(path) as server:
        yield server
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def mcp(shared: Running) -> Running:
    """The shared angel-mcp, its fake and its journal emptied."""
    shared.reset()
    return shared


@pytest.fixture
def alone(data, write) -> Iterator[Running]:
    """An angel-mcp of its own, for a test that stops the service."""
    with running(write(data)) as server:
        yield server
