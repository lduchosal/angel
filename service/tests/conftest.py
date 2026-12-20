"""Shared fixtures: a valid configuration that each test alters in one place."""

import datetime
import functools
import grp
import io
import os
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import tomli_w
from agent_support import Api, serving
from svn_support import SVN, Served, serving_svn, standard

from angel_service.clock import stamp
from angel_service.journal import Journal
from angel_service.state import Status
from angel_service.storage.database import open_database, transaction
from angel_service.storage.records import NewRequest, Request
from angel_service.storage.requests import RequestStore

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
def state_dir(tmp_path: Path) -> Path:
    """An empty state directory, private to the service."""
    path = tmp_path / "state"
    path.mkdir(mode=0o700)
    return path


@pytest.fixture
def data(group: str, secrets: dict[str, Path], state_dir: Path) -> Data:
    """A valid configuration, as the example of the specification."""
    return {
        "server": {
            "agent_socket": "/var/run/angel-service/agent.sock",
            "agent_socket_group": group,
            "human_socket": "/var/run/angel-service/human.sock",
            "human_socket_group": group,
            "state_dir": str(state_dir),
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


NOW = datetime.datetime(2026, 1, 15, 10, 0, 0, tzinfo=datetime.UTC)
TTL = datetime.timedelta(seconds=1800)


@pytest.fixture
def database(state_dir: Path) -> Iterator[sqlite3.Connection]:
    """A new database, closed after the test."""
    connection = open_database(state_dir)
    yield connection
    connection.close()


@pytest.fixture
def journal_stream() -> io.StringIO:
    """Where the journal of the store is written."""
    return io.StringIO()


@pytest.fixture
def store(database: sqlite3.Connection, journal_stream: io.StringIO) -> RequestStore:
    """A request store: 30 minutes per request, 3 open requests per agent."""
    return RequestStore(
        database, Journal(journal_stream), request_ttl=TTL, max_pending=3
    )


def _new_request(
    number: int, agent: str = "agent-a", reason: str = "essai"
) -> NewRequest:
    """A run deposit whose submission depends on ``number``."""
    return NewRequest(
        kind="run",
        agent=agent,
        task=str(number),
        reason=reason,
        submission={"kind": "run", "task": str(number), "run": {"template": "t"}},
    )


def _approve(database: sqlite3.Connection, request: Request) -> None:
    """Record an approval and move a pending request to approved, in SQL."""
    with transaction(database):
        database.execute(
            "INSERT INTO approvals (request_id, user, credential_id, public_key,"
            " authenticator_data, client_data_json, signature, nonce,"
            " payload_sha256, approved_at)"
            " VALUES (?, 'alice', 'AQIDBA', x'00', x'00', x'00', x'00', ?, ?, ?)",
            (request.id, bytes(32), request.payload_sha256, stamp(NOW)),
        )
        database.execute(
            "UPDATE requests SET status = 'approved' WHERE id = ?", (request.id,)
        )


# How to bring a new request to each state, from preparing.
_PATHS: dict[Status, list[Status]] = {
    Status.PREPARING: [],
    Status.PENDING: [Status.PENDING],
    Status.REFUSED: [Status.REFUSED],
    Status.CANCELLED: [Status.CANCELLED],
    Status.REJECTED: [Status.PENDING, Status.REJECTED],
    Status.EXPIRED: [Status.PENDING, Status.EXPIRED],
    Status.STALE: [Status.PENDING, Status.STALE],
    Status.APPROVED: [Status.PENDING, Status.APPROVED],
    Status.RUNNING: [Status.PENDING, Status.APPROVED, Status.RUNNING],
    Status.FAILED: [Status.PENDING, Status.APPROVED, Status.FAILED],
    Status.DONE: [Status.PENDING, Status.APPROVED, Status.RUNNING, Status.DONE],
    Status.UNKNOWN: [Status.PENDING, Status.APPROVED, Status.RUNNING, Status.UNKNOWN],
}


def _reach(
    store: RequestStore, database: sqlite3.Connection, status: Status, number: int
) -> Request:
    """Create a request and bring it to ``status`` by allowed transitions."""
    request = store.create(_new_request(number), NOW).request
    for step in _PATHS[status]:
        if step is Status.PENDING:
            request = store.set_pending(request.id, {"n": number}, NOW)
        elif step is Status.APPROVED:
            _approve(database, request)
        elif step is Status.EXPIRED:
            request = store.transition(request.id, Status.PENDING, step, NOW + TTL)
        else:
            current = store.get(request.id)
            assert current is not None
            request = store.transition(request.id, current.status, step, NOW)
    final = store.get(request.id)
    assert final is not None
    assert final.status is status
    return final


Reach = Callable[[Status, int], Request]


@pytest.fixture
def now() -> datetime.datetime:
    """The time of the tests."""
    return NOW


@pytest.fixture
def ttl() -> datetime.timedelta:
    """request_ttl_seconds of the store fixture."""
    return TTL


@pytest.fixture
def make_request() -> Callable[..., NewRequest]:
    """Build a run deposit: make_request(number, agent=..., reason=...)."""
    return _new_request


@pytest.fixture
def approve_request(database: sqlite3.Connection) -> Callable[[Request], None]:
    """Record an approval of a pending request and move it to approved."""
    return functools.partial(_approve, database)


@pytest.fixture
def reach(store: RequestStore, database: sqlite3.Connection) -> Reach:
    """Create a request and bring it to a state: reach(status, number)."""
    return functools.partial(_reach, store, database)


class Fixtures:
    """Any fixture by attribute: fx.store, fx.now...

    for tests that need many.
    """

    def __init__(self, request: pytest.FixtureRequest) -> None:
        self._request = request

    def __getattr__(self, name: str) -> Any:
        return self._request.getfixturevalue(name)


@pytest.fixture
def fx(request: pytest.FixtureRequest) -> Fixtures:
    """Fixtures on demand, to keep test signatures short."""
    return Fixtures(request)


@pytest.fixture
def served(tmp_path: Path) -> Iterator[Served]:
    """Repository playbooks on svnserve: trunk filled, branch of task 1400."""
    with serving_svn(tmp_path) as served:
        standard(served)
        yield served


@pytest.fixture
def merge_api(data: Data, write, state_dir: Path, served: Served) -> Iterator[Api]:
    """agent.sock with the real svn, on the repository served."""
    data["svn"]["binary"] = SVN
    data["repositories"] = [{"name": "playbooks", "url": served.url, "trunk": "trunk"}]
    with serving(write(data), state_dir, real_svn=True, deposit_wait=30) as api:
        yield api
