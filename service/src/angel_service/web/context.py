"""What the routes of human.sock share."""

import dataclasses
import datetime
import sqlite3
import uuid
from collections.abc import Awaitable, Callable

from starlette.requests import Request as HttpRequest

from angel_service.config import Config
from angel_service.human.approval import Approvals
from angel_service.human.keys import Keys
from angel_service.human.login import Logins
from angel_service.storage.records import Request
from angel_service.storage.requests import RequestStore
from angel_service.storage.sessions import Session, find_session
from angel_service.web.http import SESSION_COOKIE, ApiError, Limiter
from angel_service.web.pages import Pages

# Lot 4: refreshes the sources of a pending request and moves it to stale
# when they changed (R-UI-6). Asynchronous: it asks svn and Semaphore UI.
Freshness = Callable[[Request], Awaitable[None]]


@dataclasses.dataclass
class Human:
    """The services, the configuration and the clock of human.sock."""

    config: Config
    db: sqlite3.Connection
    keys: Keys
    logins: Logins
    approvals: Approvals
    store: RequestStore
    freshness: Freshness
    clock: Callable[[], datetime.datetime]
    pages: Pages = dataclasses.field(default_factory=Pages)
    limiter: Limiter = dataclasses.field(default_factory=Limiter)

    @property
    def origin(self) -> str:
        """The configured origin.

        Returns:
            For example https://approve.example.org.
        """
        return self.config.approval.origin

    def session(self, request: HttpRequest) -> Session | None:
        """The session of the cookie, if valid and its human still configured.

        Args:
            request: the request.

        Returns:
            The session, or None.
        """
        token = request.cookies.get(SESSION_COOKIE)
        if token is None:
            return None
        session = find_session(self.db, token, self.clock())
        return session if session and session.user in self.keys.users else None

    def require(self, request: HttpRequest) -> Session:
        """The session, or 401.

        Args:
            request: the request.

        Returns:
            The session.

        Raises:
            ApiError: no valid session.
        """
        session = self.session(request)
        if session is None:
            raise ApiError(code="not_authenticated", message="connexion requise")
        return session

    def request(self, request_id: str) -> Request:
        """A request, by the identifier of the path.

        Args:
            request_id: from the path, in the canonical form of a UUID.

        Returns:
            The request.

        Raises:
            ApiError: no such request.
        """
        try:
            canonical = str(uuid.UUID(request_id))
        except ValueError:
            canonical = ""
        found = self.store.get(canonical) if canonical == request_id else None
        if found is None:
            raise ApiError(code="not_found", message="demande inconnue")
        return found
