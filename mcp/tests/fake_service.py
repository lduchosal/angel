"""A fake angel-service on a Unix socket, recording what it receives."""

import asyncio
import dataclasses
import json
import signal
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

REQUEST_ID = "018f3c1e-7b2a-7c4d-9e5f-0123456789ab"
STATE = {
    "id": REQUEST_ID,
    "kind": "run",
    "task": "1400",
    "summary": "deploy-web, web1.example.org, simulation",
    "status": "pending",
    "duplicate": False,
    "url": f"https://approve.example.org/requests/{REQUEST_ID}",
    "created_at": "2026-01-15T10:00:00Z",
    "expires_at": "2026-01-15T10:30:00Z",
    "approved_by": None,
    "result": None,
    "error": None,
}
OUTPUT = {"offset": 0, "next_offset": 12, "complete": True, "content": "ok: [web1]\n"}


@dataclasses.dataclass
class Received:
    """One request received by the fake."""

    method: str
    path: str
    query: list[tuple[str, str]]
    headers: dict[str, str]
    body: object


class FakeService:
    """The routes of agent.sock; answers and delays set by each test."""

    def __init__(self) -> None:
        self.hold = threading.Event()
        self.reset()

    def reset(self) -> None:
        """Answer by default, hold nothing, forget what was received."""
        self.received: list[Received] = []
        self.answers: dict[str, tuple[int, object]] = {}
        self.hold.set()
        self.held: set[str] = set()
        self.abandoned: list[str] = []
        self.finished: list[str] = []
        self.version = "0.1.0"

    def app(self) -> Starlette:
        """The application."""
        prefix = "/v1/requests"
        return Starlette(
            routes=[
                Route("/v1/health", self.handle, methods=["GET"], name="health"),
                Route(prefix, self.handle, methods=["POST"], name="deposit"),
                Route(prefix, self.handle, methods=["GET"], name="listing"),
                Route(prefix + "/{id}", self.handle, methods=["GET"], name="state"),
                Route(
                    prefix + "/{id}/output", self.handle, methods=["GET"], name="output"
                ),
                Route(
                    prefix + "/{id}/cancel",
                    self.handle,
                    methods=["POST"],
                    name="cancel",
                ),
            ]
        )

    def _default(self, name: str) -> tuple[int, object]:
        """What the service answers by default."""
        defaults: dict[str, tuple[int, object]] = {
            "health": (200, {"status": "ok", "version": self.version}),
            "deposit": (202, STATE | {"status": "preparing"}),
            "listing": (200, {"requests": [STATE]}),
            "state": (200, STATE),
            "output": (200, OUTPUT),
            "cancel": (200, STATE | {"status": "cancelled"}),
        }
        return defaults[name]

    async def handle(self, request: Request) -> JSONResponse:
        """Record the request, wait if held, then answer."""
        name = str(request.scope["route"].name)
        content = await request.body()
        self.received.append(
            Received(
                request.method,
                request.url.path,
                request.query_params.multi_items(),
                dict(request.headers),
                json.loads(content) if content else None,
            )
        )
        if name in self.held:
            while not self.hold.is_set():
                if await request.is_disconnected():
                    self.abandoned.append(name)
                    return JSONResponse({})
                await asyncio.sleep(0.01)
        self.finished.append(name)
        status, body = self.answers.get(name, self._default(name))
        return JSONResponse(body, status_code=status)

    def calls(self, name: str) -> list[Received]:
        """The requests received on a path ending with ``name``."""
        return [item for item in self.received if item.path.endswith(name)]


@contextmanager
def serving(fake: FakeService, socket: Path) -> Iterator[None]:
    """Serve the fake on ``socket`` in a thread."""
    server = uvicorn.Server(
        uvicorn.Config(
            fake.app(), uds=str(socket), log_level="critical", lifespan="off"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        yield
    finally:
        fake.hold.set()
        server.handle_exit(signal.SIGTERM, None)
        thread.join(10)
