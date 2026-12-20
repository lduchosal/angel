"""The running service: both applications on their sockets (R-ARC-2)."""

import socket
import sqlite3
from pathlib import Path

from angel_service import __version__
from angel_service.agent.app import build_agent_app
from angel_service.agent.context import AgentSide
from angel_service.agent.health import Probe
from angel_service.agent.preparation import Preparations
from angel_service.clock import utc_now
from angel_service.config import Config
from angel_service.journal import Event, Journal
from angel_service.run.execute import Runs, Timing
from angel_service.run.freshness import RunContext
from angel_service.run.prepare import Sources
from angel_service.run.recovery import recover
from angel_service.server import bind_socket, serve
from angel_service.sources.semaphore import Semaphore
from angel_service.sources.svn import Svn
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app, request_store


def agent_side(
    config: Config, worker: Worker, journal: Journal, sources: Sources
) -> AgentSide:
    """What agent.sock needs: requests, preparations, executions, probes.

    Args:
        config: the valid configuration.
        worker: the database thread.
        journal: where events are written.
        sources: Semaphore and svn.

    Returns:
        The shared state of the agent routes.
    """
    store = request_store(worker.connection, journal, config.approval)
    code = next(
        r for r in config.repositories if r.name == config.semaphore.code_repository
    )
    probes = {
        "svn": Probe(lambda: sources.svn.last_changed_revision(code)),
        "semaphore": Probe(lambda: sources.semaphore.get("/templates")),
    }
    preparations = Preparations(worker, store, sources, utc_now)
    context = RunContext(worker, store, sources, journal, utc_now)
    runs = Runs(context, Timing.of(config))
    return AgentSide(config, worker, store, preparations, runs, probes, utc_now)


async def run_service(
    config: Config, connection: sqlite3.Connection, journal: Journal
) -> None:
    """Recover, create the sockets, serve until a signal, remove them (R-ARC-3).

    Args:
        config: the valid configuration.
        connection: the database; the lock of state_dir is held.
        journal: where events are written.
    """
    worker = Worker(connection)
    sources = Sources(
        config,
        Semaphore(config.semaphore),
        Svn(config.svn, config.server.state_dir / "svn"),
    )
    side = agent_side(config, worker, journal, sources)
    server = config.server
    wanted = [
        (server.agent_socket, server.agent_socket_group),
        (server.human_socket, server.human_socket_group),
    ]
    created: list[tuple[Path, socket.socket]] = []
    try:
        await recover(side.runs)
        for path, group in wanted:
            created.append((path, bind_socket(path, group)))
        agent = build_agent_app(side)
        human = build_human_app(config, worker, journal, side.runs)
        journal.emit(Event.SERVICE_STARTED, details={"version": __version__})
        await serve([(agent, created[0][1]), (human, created[1][1])])
        journal.emit(Event.SERVICE_STOPPED, details={"version": __version__})
    finally:
        await side.preparations.stop()
        await side.runs.stop()
        for probe in side.probes.values():
            await probe.stop()
        await sources.semaphore.close()
        for path, sock in created:
            sock.close()
            path.unlink(missing_ok=True)
        worker.close()
