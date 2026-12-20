"""Headers of R-UI-8 on every response, and X-Real-IP on every request."""

import ipaddress

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from angel_service.web.http import ApiError

HEADERS = {
    "content-security-policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self';"
        " connect-src 'self'; form-action 'none'; base-uri 'none';"
        " frame-ancestors 'none'"
    ),
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cache-control": "no-store",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": (
        "publickey-credentials-get=(self), publickey-credentials-create=(self)"
    ),
}


class SecurityHeaders:
    """ASGI middleware: replaces these headers on every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap an application.

        Args:
            app: the application.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Add the headers to the start of each response.

        Args:
            scope: the ASGI scope.
            receive: the ASGI receive channel.
            send: the ASGI send channel.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            """Replace the headers of R-UI-8 in the start of the response.

            Args:
                message: an ASGI message.
            """
            if message["type"] == "http.response.start":
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.decode("latin-1").lower() not in HEADERS
                ]
                headers += [(n.encode(), v.encode()) for n, v in HEADERS.items()]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


class ClientAddress:
    """ASGI middleware: 400 when X-Real-IP is absent or invalid (R-SES-6)."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap an application.

        Args:
            app: the application.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Refuse a request without a valid client address.

        Args:
            scope: the ASGI scope.
            receive: the ASGI receive channel.
            send: the ASGI send channel.
        """
        if scope["type"] == "http":
            try:
                ipaddress.ip_address(Headers(scope=scope).get("x-real-ip", ""))
            except ValueError:
                error = ApiError(
                    "invalid_request", "en-tête X-Real-IP absent ou invalide"
                )
                await error.response()(scope, receive, send)
                return
        await self.app(scope, receive, send)
