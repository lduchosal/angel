"""The application of agent.sock (§10.1)."""

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp

from angel_service.agent.context import AgentSide
from angel_service.agent.routes import AgentRoutes
from angel_service.codes import HTTP_STATUS
from angel_service.refusal import Refusal
from angel_service.storage.records import StoreError
from angel_service.web.http import ApiError

HTTP_NOT_FOUND = 404
REQUEST = "/v1/requests/{request_id}"


def build_agent_app(side: AgentSide) -> ASGIApp:
    """Build the application of agent.sock.

    Args:
        side: configuration, database and background work.

    Returns:
        The ASGI application.
    """
    routes = AgentRoutes(side)
    table = [
        Route("/v1/requests", routes.deposit, methods=["POST"]),
        Route("/v1/requests", routes.listing, methods=["GET"]),
        Route(REQUEST, routes.state, methods=["GET"]),
        Route(f"{REQUEST}/output", routes.output, methods=["GET"]),
        Route(f"{REQUEST}/cancel", routes.cancel, methods=["POST"]),
        Route("/v1/health", routes.health, methods=["GET"]),
    ]
    handlers = {
        HTTPException: _http_error,
        Refusal: _refused,
        StoreError: _refused,
        ApiError: _refused,
    }
    return Starlette(routes=table, exception_handlers=handlers)


def _refused(_request: HttpRequest, exc: Exception) -> Response:
    """Answer a refusal in the JSON form of §10, with the status of §10.3.

    Args:
        exc: a Refusal, a StoreError or an ApiError.

    Returns:
        The error.
    """
    if isinstance(exc, Refusal):
        code, details = exc.code, exc.details
    else:
        code, details = getattr(exc, "code", "invalid_request"), {}
    body = {"error": {"code": code, "message": str(exc), "details": details}}
    return JSONResponse(body, status_code=HTTP_STATUS[code])


def _http_error(_request: HttpRequest, exc: Exception) -> Response:
    """Answer an unknown route or method in the JSON form of §10.

    Args:
        exc: the HTTPException raised by the router.

    Returns:
        The error, with the status of the router.
    """
    status = exc.status_code if isinstance(exc, HTTPException) else HTTP_NOT_FOUND
    code = "not_found" if status == HTTP_NOT_FOUND else "invalid_request"
    response = ApiError(code=code, message="route inconnue").response()
    response.status_code = status
    return response
