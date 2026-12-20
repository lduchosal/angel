"""The application of agent.sock (§10.1); only its health route so far."""

import sqlite3

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp

from angel_service import __version__
from angel_service.storage.database import transaction
from angel_service.storage.worker import Worker
from angel_service.web.http import ApiError

HTTP_NOT_FOUND = 404


def _writable(connection: sqlite3.Connection) -> None:
    """Take the write lock of the database and read it, then let go (R-OPS-3).

    Args:
        connection: the database.
    """
    with transaction(connection):
        connection.execute("SELECT count(*) FROM requests").fetchone()


def build_agent_app(worker: Worker) -> ASGIApp:
    """Build the application of agent.sock.

    Args:
        worker: the database and its thread, shared with human.sock.

    Returns:
        The ASGI application.
    """

    async def health(_request: HttpRequest) -> Response:
        """Say whether the database accepts a write (R-OPS-3).

        Returns:
            200 with the version, or 503 if the database cannot be written.
        """
        try:
            await worker.run(_writable, worker.connection)
        except sqlite3.Error:
            body = {"status": "error", "version": __version__, "database": "error"}
            return JSONResponse(body, status_code=503)
        return JSONResponse({"status": "ok", "version": __version__, "database": "ok"})

    routes = [Route("/v1/health", health, methods=["GET"])]
    return Starlette(routes=routes, exception_handlers={HTTPException: _http_error})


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
