"""The application of human.sock (§10.2)."""

import datetime
import sqlite3
from collections.abc import Callable
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request as HttpRequest
from starlette.responses import FileResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp

from angel_service.clock import utc_now
from angel_service.config import Config
from angel_service.config.model import ApprovalConfig
from angel_service.human.approval import Approvals
from angel_service.human.keys import Keys
from angel_service.human.login import Logins
from angel_service.journal import Journal
from angel_service.signature.assertion import SignatureInvalidError
from angel_service.storage.records import StoreError
from angel_service.storage.requests import RequestStore
from angel_service.storage.worker import Worker
from angel_service.web.context import Execution, Human
from angel_service.web.enroll import enroll_routes
from angel_service.web.guard import ClientAddress, SecurityHeaders
from angel_service.web.http import ApiError
from angel_service.web.routes import RequestRoutes, SessionRoutes

STATIC = Path(__file__).parent / "static"
STATIC_FILES = {"angel.js": "text/javascript", "angel.css": "text/css"}


def request_store(
    connection: sqlite3.Connection, journal: Journal, approval: ApprovalConfig
) -> RequestStore:
    """The requests, with the durations and limits of [approval].

    Args:
        connection: the database.
        journal: where events are written.
        approval: section [approval].

    Returns:
        The store.
    """
    return RequestStore(
        connection,
        journal,
        request_ttl=datetime.timedelta(seconds=approval.request_ttl_seconds),
        max_pending=approval.max_pending_per_agent,
    )


def build_human_app(
    config: Config,
    worker: Worker,
    journal: Journal,
    execution: Execution,
    clock: Callable[[], datetime.datetime] = utc_now,
) -> ASGIApp:
    """Build the application of human.sock.

    Args:
        config: the valid configuration.
        worker: the database and its thread, shared with agent.sock.
        journal: where events are written.
        execution: the check of R-UI-6 before showing or signing, and the
            execution once signed.
        clock: the current time; replaced in tests.

    Returns:
        The ASGI application: X-Real-IP checked, headers of R-UI-8 added.
    """
    keys = Keys(config.users)
    connection = worker.connection
    approval = config.approval
    human = Human(
        config=config,
        db=connection,
        keys=keys,
        logins=Logins(connection, journal, approval, keys),
        approvals=Approvals(connection, journal, approval, keys),
        store=request_store(connection, journal, approval),
        execution=execution,
        clock=clock,
        worker=worker,
    )
    routes = [
        *SessionRoutes(human).routes(),
        *RequestRoutes(human).routes(),
        Route("/static/{name}", _static, methods=["GET"]),
    ]
    if approval.enrollment_enabled:
        routes += enroll_routes(human.pages, config)
    handlers = {
        ApiError: _error,
        StoreError: _error,
        SignatureInvalidError: _error,
    }
    app = Starlette(routes=routes, exception_handlers=handlers)
    return SecurityHeaders(ClientAddress(app))


def _static(request: HttpRequest) -> Response:
    """The CSS and the JavaScript of the page, nothing else (R-UI-7).

    Args:
        request: the request.

    Returns:
        The file.

    Raises:
        ApiError: any other name.
    """
    name = request.path_params["name"]
    if name not in STATIC_FILES:
        raise ApiError(code="not_found", message="fichier inconnu")
    return FileResponse(STATIC / name, media_type=STATIC_FILES[name])


def _error(_request: HttpRequest, exc: Exception) -> Response:
    """Answer a refusal as JSON, with its code of §10.3.

    Args:
        exc: an ApiError, a StoreError or a SignatureInvalidError.

    Returns:
        Its JSON response.
    """
    if isinstance(exc, ApiError):
        return exc.response()
    if isinstance(exc, StoreError):
        return ApiError(code=exc.code, message=str(exc)).response()
    message = f"signature refusée : {exc}"
    return ApiError(code="signature_invalid", message=message).response()
