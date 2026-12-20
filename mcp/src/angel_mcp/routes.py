"""The routes of the extension and the CLI, and /health (§6, R-MCP-17 to 19, 27)."""

import json
import time

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from angel_mcp.journal import Event, Journal
from angel_mcp.schemas import REQUEST_ID_TEXT
from angel_mcp.service import Answer, Service, ServiceError

HEALTHY = 200
INVALID = 400
UNHEALTHY = 503
OFFSET_DIGITS = 18


class _Invalid(Exception):
    """A parameter refused; nothing is sent to the service."""

    def __init__(self, *, message: str) -> None:
        """Keep the message for the client.

        Args:
            message: what is wrong, in French.
        """
        super().__init__(message)


def _error(code: str, message: str) -> dict[str, object]:
    """An error in the form of the service.

    Args:
        code: the code.
        message: what is wrong.

    Returns:
        ``{"error": {"code", "message", "details"}}``.
    """
    return {"error": {"code": code, "message": message, "details": {}}}


def _query(request: Request, allowed: frozenset[str]) -> dict[str, str]:
    """The query, with only the allowed parameters, each once.

    Args:
        request: the request.
        allowed: the parameters accepted.

    Returns:
        The parameters.

    Raises:
        _Invalid: agent given, an unknown or repeated parameter.
    """
    items = request.query_params.multi_items()
    names = [name for name, _ in items]
    if "agent" in names:
        raise _Invalid(message="agent : vient du jeton, jamais d'un paramètre")
    if set(names) - allowed or len(names) != len(set(names)):
        raise _Invalid(message="paramètre inconnu ou répété")
    return dict(items)


def _request_id(request: Request) -> str:
    """The identifier of the path (R-MCP-19).

    Args:
        request: the request.

    Returns:
        The identifier, a UUID.

    Raises:
        _Invalid: anything else.
    """
    value = str(request.path_params["request_id"])
    if REQUEST_ID_TEXT.fullmatch(value) is None:
        raise _Invalid(message="request_id : UUID attendu")
    return value


class ClientRoutes:
    """The five routes of §6 and /health."""

    def __init__(self, service: Service, journal: Journal) -> None:
        """Relay to ``service``.

        Args:
            service: the client of agent.sock.
            journal: where each call is written.
        """
        self._service = service
        self._journal = journal

    def routes(self) -> list[Route]:
        """The routes.

        Returns:
            The starlette routes.
        """
        prefix = "/client/v1/requests"
        return [
            Route("/health", self.health, methods=["GET"]),
            Route("/client/v1/whoami", self.whoami, methods=["GET"]),
            Route(prefix, self.relay, methods=["GET"]),
            Route(prefix + "/{request_id}", self.relay, methods=["GET"]),
            Route(prefix + "/{request_id}/output", self.relay, methods=["GET"]),
            Route(prefix + "/{request_id}/cancel", self.relay, methods=["POST"]),
        ]

    async def health(self, _request: Request) -> JSONResponse:
        """200 when the service answers healthy, 503 otherwise (R-MCP-27).

        Returns:
            ``{"status": ...}`` and nothing else.
        """
        try:
            answer = await self._service.call("GET", "/v1/health")
        except ServiceError:
            answer = None
        if answer is None or answer.status != HEALTHY:
            return JSONResponse(
                {"status": "service_unavailable"}, status_code=UNHEALTHY
            )
        return JSONResponse({"status": "ok"})

    async def whoami(self, request: Request) -> Response:
        """The agent of the token, not relayed (§6).

        Args:
            request: the request.

        Returns:
            ``{"agent": ...}``.
        """
        try:
            _query(request, frozenset())
        except _Invalid as exc:
            return JSONResponse(
                _error("invalid_request", str(exc)), status_code=INVALID
            )
        return JSONResponse({"agent": request.state.agent})

    async def relay(self, request: Request) -> Response:
        """Relay a reading or a cancellation, the answer unchanged (R-MCP-18).

        Args:
            request: the request.

        Returns:
            The answer of the service, or the error of the call.
        """
        start = time.monotonic()
        agent = str(request.state.agent)
        try:
            answer = await self._relayed(request, agent)
        except _Invalid as exc:
            answer = Answer(INVALID, _error("invalid_request", str(exc)))
        except ServiceError as exc:
            answer = Answer(exc.status, exc.body())
        error = answer.body.get("error")
        value = request.path_params.get("request_id")
        self._journal.emit(
            Event.CALL_FINISHED,
            agent=agent,
            route=request.scope["route"].path,
            request_id=value if REQUEST_ID_TEXT.fullmatch(str(value)) else None,
            code=str(error.get("code")) if isinstance(error, dict) else None,
            duration_ms=round((time.monotonic() - start) * 1000),
        )
        return JSONResponse(answer.body, status_code=answer.status)

    async def _relayed(self, request: Request, agent: str) -> Answer:
        """Check the parameters, then call the service (R-MCP-19).

        Args:
            request: the request.
            agent: the agent of the token.

        Returns:
            The answer of the service.

        Raises:
            _Invalid: a parameter refused.
        """
        route = str(request.scope["route"].path)
        if "request_id" not in request.path_params:
            _query(request, frozenset())
            return await self._service.call(
                "GET", "/v1/requests", params={"agent": agent}
            )
        path = f"/v1/requests/{_request_id(request)}"
        if route.endswith("/cancel"):
            _query(request, frozenset())
            await _empty(request)
            return await self._service.call(
                "POST", f"{path}/cancel", body={"agent": agent}
            )
        if route.endswith("/output"):
            offset = _query(request, frozenset({"offset"})).get("offset", "0")
            if (
                not offset.isascii()
                or not offset.isdigit()
                or len(offset) > OFFSET_DIGITS
            ):
                raise _Invalid(message="offset : entier positif attendu")
            params = {"agent": agent, "offset": str(int(offset))}
            return await self._service.call("GET", f"{path}/output", params=params)
        _query(request, frozenset())
        return await self._service.call("GET", path, params={"agent": agent})


async def _empty(request: Request) -> None:
    """The body of a cancellation: nothing, or an empty object.

    Args:
        request: the request.

    Raises:
        _Invalid: anything else; agent comes from the token (R-MCP-10).
    """
    content = await request.body()
    try:
        body = json.loads(content) if content.strip() else {}
    except ValueError:
        body = None
    if isinstance(body, dict) and "agent" in body:
        raise _Invalid(message="agent : vient du jeton, jamais d'un paramètre")
    if body != {}:
        raise _Invalid(message="corps vide ou {} attendu")
