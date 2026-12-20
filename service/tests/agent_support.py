"""agent.sock under test: a fake Semaphore, a gated svn and a clock."""

import asyncio
import contextlib
import dataclasses
import datetime
import io
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from fake_semaphore import FakeSemaphore
from starlette.testclient import TestClient

from angel_service.agent.app import build_agent_app
from angel_service.agent.context import AgentSide
from angel_service.agent.health import Probe
from angel_service.agent.preparation import Preparations
from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.run.execute import Runs, Timing
from angel_service.run.freshness import RunContext
from angel_service.run.prepare import Sources
from angel_service.sources.semaphore import Semaphore
from angel_service.sources.svn import Svn
from angel_service.storage.database import open_database, transaction
from angel_service.storage.worker import Worker
from angel_service.web.app import request_store

START = datetime.datetime(2026, 1, 15, 10, 0, 0, tzinfo=datetime.UTC)
TIMING = Timing(poll=0.01, max_follow=1.0, search=0.2)


class GatedSvn:
    """Svn whose trunk is at 1200, answering once the gate is open."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.gate.set()
        self.error: Exception | None = None

    async def last_changed_revision(self, _repository: object) -> int:
        await asyncio.to_thread(self.gate.wait, 10)
        if self.error is not None:
            raise self.error
        return 1200


class Clock:
    """A time that moves only when told."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime.datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += datetime.timedelta(seconds=seconds)


@dataclasses.dataclass
class Api:
    """The client of agent.sock and what stands behind it."""

    client: TestClient
    side: AgentSide
    fake: FakeSemaphore
    svn: GatedSvn
    clock: Clock
    journal: io.StringIO

    def deposit(self, **changes: object):
        body = {
            "kind": "run",
            "agent": "agent-a",
            "task": "1400",
            "reason": "Vérifier le nouveau vhost",
            "run": {"template": "deploy-web", "limit": ["web1.example.org"]},
        }
        body.update(changes)
        return self.client.post("/v1/requests", json=body)

    def state(self, request_id: str, agent: str = "agent-a", **query: object):
        params = {"agent": agent, **query}
        return self.client.get(f"/v1/requests/{request_id}", params=params)

    def approve(self, request_id: str) -> None:
        """Record a signature in SQL, as the page would, and start the run."""
        self.db(approve_in_sql, self.side.worker.connection, request_id)
        self.client.portal.call(self.side.runs.approved, request_id)

    def wait_run(self, request_id: str) -> dict:
        """Wait until the execution of a request is over; give its state."""
        deadline = time.monotonic() + 60
        while self.side.runs.running(request_id) is not None:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        return self.state(request_id).json()

    def db(self, function: Callable, *args: object):
        """Call function(*args) on the database thread, from the test."""
        return self.client.portal.call(self.side.worker.run, function, *args)


def approve_in_sql(connection: sqlite3.Connection, request_id: str) -> None:
    """An approval row and the move to approved, without a key."""
    with transaction(connection):
        (digest,) = connection.execute(
            "SELECT payload_sha256 FROM requests WHERE id = ?", (request_id,)
        ).fetchone()
        connection.execute(
            "INSERT INTO approvals (request_id, user, credential_id, public_key,"
            " authenticator_data, client_data_json, signature, nonce,"
            " payload_sha256, approved_at)"
            " VALUES (?, 'alice', 'AQIDBA', x'00', x'00', x'00', x'00', ?, ?,"
            " '2026-01-15T10:00:00Z')",
            (request_id, bytes(32), digest),
        )
        connection.execute(
            "UPDATE requests SET status = 'approved', decided_by = 'alice'"
            " WHERE id = ?",
            (request_id,),
        )


@contextlib.contextmanager
def serving(
    config_file: Path, state_dir: Path, *, real_svn: bool = False, **options: float
) -> Iterator[Api]:
    """Serve agent.sock in a test client; options go to AgentSide.

    Args:
        config_file: the configuration.
        state_dir: where the database is.
        real_svn: svn of the configuration, instead of a fixed trunk.
        options: deposit_wait, poll_interval or timeout (of preparation).
    """
    config = load_config(config_file)
    connection = open_database(state_dir)
    worker = Worker(connection)
    journal = io.StringIO()
    fake, svn, clock = FakeSemaphore(), GatedSvn(), Clock()
    semaphore = Semaphore(config.semaphore, transport=fake.transport())
    used = Svn(config.svn, state_dir / "svn") if real_svn else svn
    sources = Sources(config, semaphore, used)  # type: ignore[arg-type] -- svn simulé
    store = request_store(connection, Journal(journal), config.approval)
    timeout = options.pop("timeout", None)
    preparations = Preparations(worker, store, sources, clock, timeout)
    context = RunContext(worker, store, sources, Journal(journal), clock)
    runs = Runs(context, TIMING)
    probes = {"svn": Probe(lambda: svn.last_changed_revision(None))}
    side = AgentSide(
        config, worker, store, preparations, runs, probes, clock, **options
    )
    with TestClient(build_agent_app(side), base_url="http://angel") as client:
        try:
            yield Api(client, side, fake, svn, clock, journal)
        finally:
            svn.gate.set()
            client.portal.call(preparations.stop)
            client.portal.call(runs.stop)
            client.portal.call(probes["svn"].stop)
            client.portal.call(semaphore.close)
    worker.close()
    connection.close()
