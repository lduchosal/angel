"""Requests and responses of human.sock: checks of §9.3 and errors of §10."""

import collections
import datetime
import ipaddress
import json

from starlette.requests import Request
from starlette.responses import JSONResponse

from angel_service.codes import HTTP_STATUS
from angel_service.signature.assertion import (
    Assertion,
    SignatureInvalidError,
    b64url_decode,
)

BODY_LIMIT = 64 * 1024
SESSION_COOKIE = "__Host-angel_session"
FAILURES_ALLOWED = 10
WINDOW = datetime.timedelta(seconds=60)


class ApiError(Exception):
    """An error answered as JSON, with its code of §10.3."""

    def __init__(self, code: str, message: str) -> None:
        """Build the error.

        Args:
            code: a code of §10.3.
            message: in French, without secret, path or trace (R-API-5).
        """
        super().__init__(message)
        self.code = code
        self.message = message

    def response(self) -> JSONResponse:
        """Answer the error.

        Returns:
            ``{"error": {"code", "message", "details"}}`` with its HTTP status.
        """
        body = {"error": {"code": self.code, "message": self.message, "details": {}}}
        return JSONResponse(body, status_code=HTTP_STATUS[self.code])


def client_address(request: Request) -> str:
    """The address set by the proxy in X-Real-IP (R-SES-6).

    Args:
        request: the request.

    Returns:
        The address, normalised.

    Raises:
        ApiError: header absent or not an IP address.
    """
    try:
        return str(ipaddress.ip_address(request.headers.get("x-real-ip", "")))
    except ValueError:
        message = "en-tête X-Real-IP absent ou invalide"
        raise ApiError(code="invalid_request", message=message) from None


async def read_json(request: Request, origin: str) -> dict[str, object]:
    """Read the body of a human POST (R-SES-4, §10).

    Args:
        request: the request.
        origin: the configured origin.

    Returns:
        The JSON object of the body.

    Raises:
        ApiError: other origin, other content type, body over 64 KiB, or
            not a JSON object.
    """
    if request.headers.get("origin") != origin:
        raise ApiError(code="origin_invalid", message="origine de la requête refusée")
    return await read_object(request)


async def read_object(request: Request) -> dict[str, object]:
    """Read a JSON object of 64 KiB at most (§10).

    Args:
        request: the request.

    Returns:
        The JSON object of the body; an empty body is an empty object.

    Raises:
        ApiError: other content type, body over 64 KiB, or not a JSON object.
    """
    media = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media != "application/json":
        raise ApiError(
            code="invalid_request", message="Content-Type: application/json attendu"
        )
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > BODY_LIMIT:
            raise ApiError(code="body_too_large", message="corps de plus de 64 Kio")
    try:
        value = json.loads(body.decode("utf-8")) if body else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(code="invalid_request", message="JSON invalide") from None
    if not isinstance(value, dict):
        raise ApiError(code="invalid_request", message="objet JSON attendu")
    return value


def parse_credential(body: dict[str, object]) -> Assertion:
    """Read a PublicKeyCredential sent by the page.

    Args:
        body: the JSON body.

    Returns:
        The assertion, decoded.

    Raises:
        ApiError: a field is missing or malformed.
    """
    response = body.get("response")
    fields = ("clientDataJSON", "authenticatorData", "signature")
    if (
        body.get("type") != "public-key"
        or not isinstance(body.get("id"), str)
        or body.get("rawId") != body.get("id")
        or not isinstance(response, dict)
        or not all(isinstance(response.get(name), str) for name in fields)
    ):
        raise ApiError(code="invalid_request", message="réponse de la clé incomplète")
    try:
        client_data, authenticator_data, signature = (
            b64url_decode(str(response[name])) for name in fields
        )
        b64url_decode(str(body["id"]))
    except SignatureInvalidError:
        raise ApiError(
            code="invalid_request", message="réponse de la clé mal encodée"
        ) from None
    return Assertion(str(body["id"]), client_data, authenticator_data, signature)


class Limiter:
    """Over 10 failures in 60 s, 429 for 60 s (R-SES-5); one count per key."""

    def __init__(self) -> None:
        """Start without failure."""
        self._failures: dict[str, collections.deque[datetime.datetime]] = {}
        self._blocked: dict[str, datetime.datetime] = {}

    def check(self, key: str, now: datetime.datetime) -> None:
        """Refuse a key that is blocked.

        Args:
            key: a client address or a session.
            now: the current time.

        Raises:
            ApiError: the key is blocked.
        """
        until = self._blocked.get(key)
        if until is not None and now < until:
            raise ApiError(
                code="too_many_attempts", message="trop d'échecs, réessayer dans 60 s"
            )

    def fail(self, key: str, now: datetime.datetime) -> None:
        """Count a failure; block the key beyond 10 in 60 s.

        Args:
            key: a client address or a session.
            now: the current time.
        """
        failures = self._failures.setdefault(key, collections.deque())
        failures.append(now)
        while failures and failures[0] <= now - WINDOW:
            failures.popleft()
        if len(failures) > FAILURES_ALLOWED:
            self._blocked[key] = now + WINDOW
            failures.clear()
