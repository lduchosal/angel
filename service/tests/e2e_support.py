"""The service wired as in production, for the end-to-end tests (T-E2E-1, T-EXT-16).

Used by service/tests/test_e2e.py and by the browser tests of e2e/.
"""

import asyncio
import contextlib
import hashlib
import io
import signal
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import tomli_w
import uvicorn
from agent_support import GatedSvn
from fake_semaphore import FakeSemaphore
from mcp_support import TOKENS

from angel_service.agent.app import build_agent_app
from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.run.prepare import Sources
from angel_service.service import agent_side
from angel_service.sources.semaphore import Semaphore
from angel_service.sources.svn import Svn
from angel_service.storage.database import open_database
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app

ORIGIN = "https://approve.example.org"
DONE = {"done", "failed", "unknown", "stale", "refused", "expired", "cancelled"}


@contextlib.contextmanager
def service(
    config_file: Path, state_dir: Path, *, real_svn: bool = False
) -> Iterator[FakeSemaphore]:
    """Angel-service, both sockets served from one loop, as run_service does."""
    config = load_config(config_file)
    connection = open_database(state_dir)
    worker = Worker(connection)
    journal = Journal(io.StringIO())
    fake = FakeSemaphore()
    semaphore = Semaphore(config.semaphore, transport=fake.transport())
    svn = Svn(config.svn, state_dir / "svn") if real_svn else GatedSvn()
    sources = Sources(config, semaphore, svn)  # type: ignore[arg-type] -- svn simulé
    side = agent_side(config, worker, journal, sources)
    apps = [
        (build_agent_app(side), config.server.agent_socket),
        (
            build_human_app(config, worker, journal, side.runs),
            config.server.human_socket,
        ),
    ]
    servers = [
        uvicorn.Server(
            uvicorn.Config(app, uds=str(path), log_level="critical", lifespan="off")
        )
        for app, path in apps
    ]

    async def serve() -> None:
        try:
            await asyncio.gather(*(server.serve() for server in servers))
        finally:
            await side.preparations.stop()
            await side.runs.stop()
            await semaphore.close()

    thread = threading.Thread(target=asyncio.run, args=(serve(),), daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not all(server.started for server in servers):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    try:
        yield fake
    finally:
        for server in servers:
            server.handle_exit(signal.SIGTERM, None)
        thread.join(10)
        worker.close()
        connection.close()


def human(socket: Path) -> httpx.Client:
    """A browser behind nginx: the origin and the address of the client."""
    return httpx.Client(
        transport=httpx.HTTPTransport(uds=str(socket)),
        base_url="http://approve.example.org",
        headers={"Origin": ORIGIN, "X-Real-IP": "192.0.2.10"},
        trust_env=False,
    )


def mcp_config(path: Path, agent_socket: Path) -> Path:
    path.write_text(
        tomli_w.dumps(
            {
                "mcp": {
                    "listen": "127.0.0.1:8750",
                    "allowed_hosts": ["127.0.0.1:8750"],
                    "service_socket": str(agent_socket),
                    "request_timeout_seconds": 55,
                },
                "agents": [
                    {
                        "name": "agent-a",
                        "token_sha256": hashlib.sha256(
                            TOKENS["agent-a"].encode()
                        ).hexdigest(),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


async def finished(agent, state: dict) -> dict:
    """The state of a request once it has ended, read as an agent does."""
    deadline = time.monotonic() + 60
    while state["status"] not in DONE:
        assert time.monotonic() < deadline
        read = await agent.call_tool(
            "angel_status", {"request_id": state["id"], "wait_seconds": 5}
        )
        state = read.structured_content
    return state
