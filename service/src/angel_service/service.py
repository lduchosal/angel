"""The running service: both applications on their sockets (R-ARC-2)."""

import socket
import sqlite3
from pathlib import Path

from angel_service import __version__
from angel_service.agent.app import build_agent_app
from angel_service.config import Config
from angel_service.journal import Event, Journal
from angel_service.server import bind_socket, serve
from angel_service.storage.records import Request
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app


async def _not_checked_yet(_request: Request) -> None:
    """The freshness check of R-UI-6 arrives with step 4 of lot 4 (ken #1397)."""


async def run_service(
    config: Config, connection: sqlite3.Connection, journal: Journal
) -> None:
    """Create the sockets, serve until a signal, then remove them (R-ARC-3).

    Args:
        config: the valid configuration.
        connection: the database; the lock of state_dir is held.
        journal: where events are written.
    """
    worker = Worker(connection)
    server = config.server
    wanted = [
        (server.agent_socket, server.agent_socket_group),
        (server.human_socket, server.human_socket_group),
    ]
    created: list[tuple[Path, socket.socket]] = []
    try:
        for path, group in wanted:
            created.append((path, bind_socket(path, group)))
        agent = build_agent_app(worker)
        human = build_human_app(config, worker, journal, _not_checked_yet)
        journal.emit(Event.SERVICE_STARTED, details={"version": __version__})
        await serve([(agent, created[0][1]), (human, created[1][1])])
        journal.emit(Event.SERVICE_STOPPED, details={"version": __version__})
    finally:
        for path, sock in created:
            sock.close()
            path.unlink(missing_ok=True)
        worker.close()
