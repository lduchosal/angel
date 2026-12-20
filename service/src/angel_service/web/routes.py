"""Routes of human.sock (§10.2): one method per route."""

from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from angel_service.signature.assertion import SignatureInvalidError
from angel_service.storage.listing import human_list
from angel_service.storage.runs import read_diffs
from angel_service.storage.sessions import close_session
from angel_service.web.context import Human
from angel_service.web.http import (
    SESSION_COOKIE,
    ApiError,
    client_address,
    parse_credential,
    read_json,
)
from angel_service.web.pages import detail, list_item

COMMENT_LENGTH = 500
DIGEST_BYTES = 32

LOGIN_PATH = "/login"


class SessionRoutes:
    """Login and logout (§9.3)."""

    def __init__(self, human: Human) -> None:
        """Use the shared context.

        Args:
            human: the context.
        """
        self.human = human

    def routes(self) -> list[Route]:
        """List the routes.

        Returns:
            The routes.
        """
        return [
            Route(LOGIN_PATH, self.login_page, methods=["GET"]),
            Route("/api/login/options", self.login_options, methods=["POST"]),
            Route("/api/login", self.login, methods=["POST"]),
            Route("/api/logout", self.logout, methods=["POST"]),
        ]

    def login_page(self, _request: HttpRequest) -> Response:
        """Show the login page.

        Returns:
            The page.
        """
        return self.human.pages.render("login.html", {})

    async def login_options(self, request: HttpRequest) -> Response:
        """Give a login challenge, bound to the client address (R-SES-7).

        Args:
            request: the request.

        Returns:
            The options of navigator.credentials.get().
        """
        address = client_address(request)
        await read_json(request, self.human.origin)
        self.human.limiter.check(f"login:{address}", self.human.clock())
        options = await self.human.worker.run(
            self.human.logins.options, address, self.human.clock()
        )
        return JSONResponse(options)

    async def login(self, request: HttpRequest) -> Response:
        """Check the assertion and set the session cookie (R-SES-3, R-SES-5).

        Args:
            request: the request.

        Returns:
            The human, and the cookie.

        Raises:
            SignatureInvalidError: refused; counted for this address.
            ApiError: malformed; counted for this address.
        """
        address = client_address(request)
        body = await read_json(request, self.human.origin)
        now = self.human.clock()
        key = f"login:{address}"
        self.human.limiter.check(key, now)
        try:
            assertion = parse_credential(body)
            result = await self.human.worker.run(
                self.human.logins.login, address, assertion, now
            )
        except (SignatureInvalidError, ApiError):
            self.human.limiter.fail(key, now)
            raise
        response = JSONResponse({"user": result.user})
        response.set_cookie(
            SESSION_COOKIE,
            result.token,
            max_age=self.human.config.approval.session_ttl_seconds,
            path="/",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return response

    async def logout(self, request: HttpRequest) -> Response:
        """Close the session and delete the cookie.

        Args:
            request: the request.

        Returns:
            An empty object.
        """
        await read_json(request, self.human.origin)
        session = await self.human.require(request)
        await self.human.worker.run(close_session, self.human.db, session)
        response = JSONResponse({})
        response.delete_cookie(
            SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict"
        )
        return response


class RequestRoutes:
    """List, detail, challenge, signature and refusal (§10.2, §11)."""

    def __init__(self, human: Human) -> None:
        """Use the shared context.

        Args:
            human: the context.
        """
        self.human = human

    def routes(self) -> list[Route]:
        """List the routes.

        Returns:
            The routes.
        """
        return [
            Route("/", self.index, methods=["GET"]),
            Route("/requests/{id}", self.show, methods=["GET"]),
            Route("/api/requests/{id}/challenge", self.challenge, methods=["POST"]),
            Route("/api/requests/{id}/approve", self.approve, methods=["POST"]),
            Route("/api/requests/{id}/reject", self.reject, methods=["POST"]),
        ]

    async def index(self, request: HttpRequest) -> Response:
        """The list, as a page or as JSON for its refresh (§11.1).

        Args:
            request: the request.

        Returns:
            The page, the JSON list, or a redirection to the login.

        Raises:
            ApiError: JSON asked without a session.
        """
        session = await self.human.session(request)
        wants_json = "application/json" in request.headers.get("accept", "")
        if session is None and wants_json:
            raise ApiError(code="not_authenticated", message="connexion requise")
        if session is None:
            return RedirectResponse(LOGIN_PATH, status_code=303)
        now = self.human.clock()
        found = await self.human.worker.run(human_list, self.human.db)
        items = [list_item(request, now) for request in found]
        if wants_json:
            return JSONResponse({"requests": items})
        context = {"user": session.user, "requests": items}
        return self.human.pages.render("list.html", context)

    async def show(self, request: HttpRequest) -> Response:
        """The detail; a pending request is checked again first (R-UI-6).

        Args:
            request: the request.

        Returns:
            The page, or a redirection to the login.
        """
        session = await self.human.session(request)
        if session is None:
            return RedirectResponse(LOGIN_PATH, status_code=303)
        found = await self.human.request(request.path_params["id"])
        if found.status == "pending":
            await self.human.execution.refresh(found)
            found = await self.human.request(found.id)
        diffs = None
        if found.kind == "merge":
            worker = self.human.worker
            diffs = await worker.run(read_diffs, worker.connection, found.id)
        context = detail(found, self.human.clock(), diffs)
        context["user"] = session.user
        return self.human.pages.render("detail.html", context)

    async def challenge(self, request: HttpRequest) -> Response:
        """A challenge for the payload the page shows (R-SIG-3).

        Args:
            request: the request.

        Returns:
            The options of navigator.credentials.get().

        Raises:
            ApiError: payload_sha256 is not 64 hexadecimal characters.
        """
        body = await read_json(request, self.human.origin)
        session = await self.human.require(request)
        found = await self.human.request(request.path_params["id"])
        shown = body.get("payload_sha256")
        try:
            digest = bytes.fromhex(shown) if isinstance(shown, str) else b""
        except ValueError:
            digest = b""
        if len(digest) != DIGEST_BYTES:
            raise ApiError(code="invalid_request", message="payload_sha256 invalide")
        options = await self.human.worker.run(
            self.human.approvals.challenge,
            found.id,
            session,
            digest,
            self.human.clock(),
        )
        return JSONResponse(options)

    async def approve(self, request: HttpRequest) -> Response:
        """Check the signature and approve (R-SIG-5); failures are counted.

        Args:
            request: the request.

        Returns:
            The new state.

        Raises:
            SignatureInvalidError: refused; counted for this session.
            ApiError: malformed; counted for this session.
        """
        body = await read_json(request, self.human.origin)
        session = await self.human.require(request)
        key = f"approve:{session.token_sha256.hex()}"
        now = self.human.clock()
        self.human.limiter.check(key, now)
        found = await self.human.request(request.path_params["id"])
        await self.human.execution.refresh(found)
        try:
            assertion = parse_credential(body)
            await self.human.worker.run(
                self.human.approvals.approve, found.id, session, assertion, now
            )
        except (SignatureInvalidError, ApiError):
            self.human.limiter.fail(key, now)
            raise
        self.human.execution.approved(found.id)
        return JSONResponse({"status": "approved"})

    async def reject(self, request: HttpRequest) -> Response:
        """Refuse a pending request; a session is enough (R-SES-2).

        Args:
            request: the request.

        Returns:
            The new state.

        Raises:
            ApiError: the comment is not a text of 500 characters at most.
        """
        body = await read_json(request, self.human.origin)
        session = await self.human.require(request)
        found = await self.human.request(request.path_params["id"])
        comment = body.get("comment")
        if comment is not None and (
            not isinstance(comment, str) or len(comment) > COMMENT_LENGTH
        ):
            raise ApiError(code="invalid_request", message="commentaire trop long")
        await self.human.worker.run(
            self.human.approvals.reject,
            found.id,
            session,
            comment or None,
            self.human.clock(),
        )
        return JSONResponse({"status": "rejected"})
