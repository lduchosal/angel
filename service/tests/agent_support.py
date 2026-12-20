"""agent.sock under test: a fake Semaphore, a gated svn and a clock."""

import asyncio
import contextlib
import dataclasses
import datetime
import io
import threading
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
from angel_service.run.prepare import Sources
from angel_service.sources.semaphore import Semaphore
from angel_service.storage.database import open_database
from angel_service.storage.worker import Worker
from angel_service.web.app import request_store

START = datetime.datetime(2026, 1, 15, 10, 0, 0, tzinfo=datetime.UTC)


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

    def db(self, function: Callable, *args: object):
        """Call function(*args) on the database thread, from the test."""
        return self.client.portal.call(self.side.worker.run, function, *args)


@contextlib.contextmanager
def serving(config_file: Path, state_dir: Path, **options: float) -> Iterator[Api]:
    """Serve agent.sock in a test client; options go to AgentSide.

    Args:
        config_file: the configuration.
        state_dir: where the database is.
        options: deposit_wait, poll_interval or timeout (of preparation).
    """
    config = load_config(config_file)
    connection = open_database(state_dir)
    worker = Worker(connection)
    journal = io.StringIO()
    fake, svn, clock = FakeSemaphore(), GatedSvn(), Clock()
    semaphore = Semaphore(config.semaphore, transport=fake.transport())
    sources = Sources(config, semaphore, svn)  # type: ignore[arg-type]
    store = request_store(connection, Journal(journal), config.approval)
    timeout = options.pop("timeout", None)
    preparations = Preparations(worker, store, sources, clock, timeout)
    probes = {"svn": Probe(lambda: svn.last_changed_revision(None))}
    side = AgentSide(config, worker, store, preparations, probes, clock, **options)
    with TestClient(build_agent_app(side), base_url="http://angel") as client:
        try:
            yield Api(client, side, fake, svn, clock, journal)
        finally:
            svn.gate.set()
            client.portal.call(preparations.stop)
            client.portal.call(probes["svn"].stop)
            client.portal.call(semaphore.close)
    worker.close()
    connection.close()
