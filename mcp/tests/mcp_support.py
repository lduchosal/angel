"""Angel-mcp under test: the real application before a fake service."""

import asyncio
import contextlib
import dataclasses
import functools
import io
import signal
import socket
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import httpx2
import uvicorn
from fake_service import FakeService, serving
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from angel_mcp.app import build_app
from angel_mcp.config import McpConfig, load_config
from angel_mcp.journal import Journal
from angel_mcp.service import Service


def synchronous(test: Callable[..., Awaitable[None]]) -> Callable[..., None]:
    """Run an asynchronous test with asyncio.run, as the service tests do."""

    @functools.wraps(test)
    def wrapper(*args: Any, **kwargs: Any) -> None:
        asyncio.run(test(*args, **kwargs))

    return wrapper


TOKENS = {"agent-a": "jeton-de-test-agent-a", "agent-b": "jeton-de-test-agent-b"}


@dataclasses.dataclass
class Running:
    """A running angel-mcp and its fake service."""

    fake: FakeService
    url: str
    host: str
    journal: io.StringIO
    socket: Path

    def headers(self, agent: str | None = "agent-a") -> dict[str, str]:
        """Host, and the token of ``agent``."""
        sent = {"Host": self.host}
        if agent is not None:
            sent["Authorization"] = f"Bearer {TOKENS[agent]}"
        return sent

    def http(self, agent: str | None = "agent-a", **headers: str) -> httpx.Client:
        """A plain HTTP client, as the extension or the CLI."""
        sent = self.headers(agent) | headers
        return httpx.Client(
            base_url=self.url, headers=sent, trust_env=False, timeout=30
        )

    def reset(self) -> None:
        """Forget what the fake received and what the journal holds."""
        self.fake.reset()
        self.journal.seek(0)
        self.journal.truncate()

    @contextlib.contextmanager
    def restarted(self) -> Iterator[None]:
        """The fake service, started again on its socket."""
        with serving(self.fake, self.socket):
            yield

    @contextlib.asynccontextmanager
    async def client(self, agent: str = "agent-a") -> AsyncIterator[Client]:
        """The official MCP client, with the token of ``agent``."""
        headers = {"Authorization": f"Bearer {TOKENS[agent]}"}
        async with (
            httpx2.AsyncClient(headers=headers, trust_env=False, timeout=30) as http,
            Client(
                streamable_http_client(f"{self.url}/mcp", http_client=http)
            ) as client,
        ):
            yield client


def _config(path: Path, port: int) -> McpConfig:
    """Load the configuration of the tests from ``path``, made for ``port``."""
    text = path.read_text(encoding="utf-8").replace("8750", str(port))
    path.write_text(text, encoding="utf-8")
    return load_config(path)


@contextlib.contextmanager
def running(
    config_path: Path, timeout: float = 5.0, *, fake_service: bool = True
) -> Iterator[Running]:
    """Run angel-mcp, on a port already bound, before a fake service.

    Without fake_service, angel-mcp calls whatever serves service_socket: the real
    service in T-E2E-1.
    """
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    config = _config(config_path, port)
    fake = FakeService()
    journal = io.StringIO()
    service = Service(config.service_socket, timeout)
    app = build_app(config, service, Journal(journal))
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="critical", lifespan="off", access_log=False)
    )

    async def serve() -> None:
        try:
            async with app.lifespan():
                await server.serve(sockets=[listener])
        finally:
            await service.close()

    thread = threading.Thread(target=asyncio.run, args=(serve(),), daemon=True)
    behind = (
        serving(fake, config.service_socket)
        if fake_service
        else contextlib.nullcontext()
    )
    with behind:
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        try:
            yield Running(
                fake,
                f"http://127.0.0.1:{port}",
                f"127.0.0.1:{port}",
                journal,
                config.service_socket,
            )
        finally:
            fake.hold.set()
            server.handle_exit(signal.SIGTERM, None)
            thread.join(10)
            listener.close()
