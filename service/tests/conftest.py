"""Shared fixtures: a valid configuration that each test alters in one place."""

import grp
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import tomli_w

Data = dict[str, Any]


@pytest.fixture
def group() -> str:
    """Name of a group that exists on the test machine."""
    return grp.getgrgid(os.getgid()).gr_name


@pytest.fixture
def secrets(tmp_path: Path) -> dict[str, Path]:
    """Secret files with mode 0600 and a fake svn program."""
    paths = {"token": tmp_path / "semaphore.token", "key": tmp_path / "svn.key"}
    for path in paths.values():
        path.write_text("secret-de-test\n", encoding="utf-8")
        path.chmod(0o600)
    svn = tmp_path / "svn"
    svn.write_text("#!/bin/sh\n", encoding="utf-8")
    svn.chmod(0o755)
    paths["svn"] = svn
    return paths


@pytest.fixture
def data(group: str, secrets: dict[str, Path]) -> Data:
    """A valid configuration, as the example of the specification."""
    return {
        "server": {
            "agent_socket": "/var/run/angel-service/agent.sock",
            "agent_socket_group": group,
            "human_socket": "/var/run/angel-service/human.sock",
            "human_socket_group": group,
            "state_dir": "/var/db/angel-service",
        },
        "approval": {
            "origin": "https://approve.example.org",
            "rp_id": "approve.example.org",
            "rp_name": "angel",
            "request_ttl_seconds": 1800,
            "challenge_ttl_seconds": 120,
            "session_ttl_seconds": 28800,
            "max_pending_per_agent": 20,
            "prepare_timeout_seconds": 900,
            "enrollment_enabled": False,
        },
        "users": [
            {
                "name": "alice",
                "user_handle": "5f1d0c7be2a94c3f8a6b1e0d9c8b7a65",
                "credentials": [
                    {"label": "cle principale", "id": "AQIDBA", "public_key": "pQECAyY"}
                ],
            }
        ],
        "agents": [{"name": "agent-a", "branch_prefix": "branches/agent-a/"}],
        "semaphore": {
            "url": "https://semaphore.example.org",
            "project_id": 1,
            "token_file": str(secrets["token"]),
            "timeout_seconds": 30,
            "poll_interval_seconds": 2,
            "max_follow_seconds": 21600,
            "code_repository": "playbooks",
            "code_repository_id": 4,
            "denied_templates": [],
        },
        "svn": {
            "binary": str(secrets["svn"]),
            "ssh_command": f"/usr/bin/ssh -i {secrets['key']} -o BatchMode=yes",
            "timeout_seconds": 300,
            "max_diff_bytes": 2097152,
            "max_changed_files": 2000,
        },
        "repositories": [
            {
                "name": "playbooks",
                "url": "svn+ssh://svn@svn.example.org/playbooks",
                "trunk": "trunk",
            }
        ],
    }


@pytest.fixture
def write(tmp_path: Path) -> Callable[[Data], Path]:
    """Write a configuration dictionary to a TOML file and return its path."""

    def _write(content: Data) -> Path:
        path = tmp_path / "angel.toml"
        path.write_text(tomli_w.dumps(content), encoding="utf-8")
        return path

    return _write


@pytest.fixture
def config_file(data: Data, write: Callable[[Data], Path]) -> Path:
    """The valid configuration, written to a file."""
    return write(data)
