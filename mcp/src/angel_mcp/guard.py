"""The ASGI layer in front of the whole application (R-MCP-8 to 12, 22, 23, 31)."""

import asyncio
import collections
import hashlib
import hmac
import json
from contextlib import AbstractAsyncContextManager

from starlette.applications import Starlette
from starlette.types import Message, Receive, Scope, Send

from angel_mcp.config import McpConfig
from angel_mcp.journal import Event, Journal

BODY_LIMIT = 64 * 1024
MAX_CALLS = 10
OPEN_PATHS = frozenset({"/health"})


async def _answer(send: Send, status: int, code: str, message: str) -> None:
    """Answer an error in the JSON form of the service.

    Args:
        send: the ASGI send.
        status: the HTTP status.
        code: the error code.
        message: the message, without detail on the token.
    """
    body = json.dumps(
        {"error": {"code": code, "message": message, "details": {}}},
        ensure_ascii=False,
    ).encode("utf-8")
    headers = [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class Guard:
    """Host, Origin, token, body size and concurrency, before anything else."""

    def __init__(self, app: Starlette, config: McpConfig, journal: Journal) -> None:
        """Guard ``app``.

        Args:
            app: the MCP application and the routes of §6.
            config: the configuration.
            journal: where refusals are written, without the token.
        """
        self._app = app
        self._hosts = frozenset(config.allowed_hosts)
        self._agents = [(agent.token_sha256, agent.name) for agent in config.agents]
        self._journal = journal
        self._calls: collections.Counter[str] = collections.Counter()

    def lifespan(self) -> AbstractAsyncContextManager[object]:
        """The lifespan of the application, run by serve() itself.

        Returns:
            The context that starts and stops the MCP session manager.
        """
        return self._app.router.lifespan_context(self._app)

    def _agent(self, headers: dict[bytes, bytes]) -> str | None:
        """The agent of the bearer token (R-MCP-9).

        Every digest is compared in constant time, even after a match.

        Args:
            headers: the request headers.

        Returns:
            The agent, or None.
        """
        value = headers.get(b"authorization", b"")
        scheme, _, token = value.partition(b" ")
        digest = hashlib.sha256(token).digest()
        found = None
        for expected, name in self._agents:
            if hmac.compare_digest(digest, expected) and scheme == b"Bearer":
                found = name
        return found

    async def _refuse(
        self, send: Send, path: str, reason: str, status: int, code: str
    ) -> None:
        """Write auth.refused and answer.

        Args:
            send: the ASGI send.
            path: the route asked.
            reason: host, origin, token, size or concurrency.
            status: the HTTP status.
            code: the error code.
        """
        self._journal.emit(
            Event.AUTH_REFUSED, level="warning", route=path, reason=reason
        )
        messages = {
            "host": "hôte refusé",
            "origin": "requête d'une page web refusée",
            "token": "jeton absent ou inconnu",
            "size": "corps de plus de 64 Kio",
            "concurrency": "plus de 10 requêtes simultanées",
        }
        await _answer(send, status, code, messages[reason])

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Check the request, then pass it on with its agent in its state.

        Args:
            scope: the ASGI scope.
            receive: the ASGI receive.
            send: the ASGI send.
        """
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        path = str(scope["path"])
        if headers.get(b"host", b"").decode("latin-1") not in self._hosts:
            await self._refuse(send, path, "host", 403, "origin_invalid")
            return
        if b"origin" in headers:
            await self._refuse(send, path, "origin", 403, "origin_invalid")
            return
        agent = None if path in OPEN_PATHS else self._agent(headers)
        if agent is None and path not in OPEN_PATHS:
            await self._refuse(send, path, "token", 401, "not_authenticated")
            return
        body = await _body(receive)
        if body is None:
            await self._refuse(send, path, "size", 413, "body_too_large")
            return
        await self._pass(scope, (body, receive), send, agent)

    async def _pass(
        self,
        scope: Scope,
        received: tuple[bytes, Receive],
        send: Send,
        agent: str | None,
    ) -> None:
        """Count the calls of the agent and hand the request on (R-MCP-23).

        Args:
            scope: the ASGI scope.
            received: the body read, and the original receive for
                http.disconnect.
            send: the ASGI send.
            agent: the agent, None on /health.
        """
        if agent is not None and self._calls[agent] >= MAX_CALLS:
            await self._refuse(
                send, str(scope["path"]), "concurrency", 429, "too_many_attempts"
            )
            return
        body, receive = received
        disconnected = asyncio.Event()
        scope.setdefault("state", {}).update(agent=agent, disconnected=disconnected)
        if agent is not None:
            self._calls[agent] += 1
        watcher = asyncio.create_task(_watch(receive, disconnected))
        try:
            await self._app(scope, _replay(body, disconnected), send)
        finally:
            watcher.cancel()
            if agent is not None:
                self._calls[agent] -= 1


async def _body(receive: Receive) -> bytes | None:
    """The whole body, 64 KiB at most (R-MCP-22).

    Args:
        receive: the ASGI receive.

    Returns:
        The body, or None beyond 64 KiB.
    """
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return bytes(body)
        body += message.get("body", b"")
        if len(body) > BODY_LIMIT:
            return None
        if not message.get("more_body", False):
            return bytes(body)


async def _watch(receive: Receive, disconnected: asyncio.Event) -> None:
    """Wait for the client to go away (R-MCP-24).

    Args:
        receive: the original receive, once the body is read.
        disconnected: set when the client disconnects.
    """
    # Le corps entier est lu : selon ASGI, seul http.disconnect peut suivre.
    await receive()
    disconnected.set()


def _replay(body: bytes, disconnected: asyncio.Event) -> Receive:
    """A receive that gives the body read, then waits for the disconnection.

    Args:
        body: the body already read.
        disconnected: set by the watcher.

    Returns:
        The new receive.
    """
    sent = False

    async def replay() -> Message:
        """The body first, then http.disconnect once the client is gone.

        Returns:
            The next ASGI message.
        """
        nonlocal sent
        if sent:
            await disconnected.wait()
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replay
