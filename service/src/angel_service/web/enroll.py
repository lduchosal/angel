"""Enrollment of a key: options only, the service records nothing (§9.4)."""

import hashlib
import hmac
import secrets

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from angel_service.config import Config
from angel_service.config.model import ApprovalConfig
from angel_service.config.sections import USER_NAME
from angel_service.signature.assertion import b64url_encode
from angel_service.web.http import ApiError, read_json
from angel_service.web.pages import Pages

ES256, EDDSA = -7, -8
HANDLE_BYTES = 16


def creation_options(
    name: str, handle: bytes, approval: ApprovalConfig
) -> dict[str, object]:
    """The options of navigator.credentials.create() (R-ENR-2).

    They do not tell whether ``name`` is configured: no list of keys to
    exclude, and a handle that looks the same for a configured name or not.

    Args:
        name: the name typed on the page.
        handle: its user handle.
        approval: section [approval].

    Returns:
        The options; the challenge is not kept, nothing is recorded.
    """
    return {
        "challenge": b64url_encode(secrets.token_bytes(32)),
        "rp": {"id": approval.rp_id, "name": approval.rp_name},
        "user": {"id": b64url_encode(handle), "name": name, "displayName": name},
        "pubKeyCredParams": [
            {"type": "public-key", "alg": ES256},
            {"type": "public-key", "alg": EDDSA},
        ],
        "attestation": "none",
        "authenticatorSelection": {
            "userVerification": "required",
            "residentKey": "discouraged",
        },
        "timeout": approval.challenge_ttl_seconds * 1000,
    }


def _derived(key: bytes, name: str) -> bytes:
    """The handle given to a name absent from the configuration.

    Args:
        key: a key that lives as long as the process.
        name: the name typed.

    Returns:
        A handle, stable for the name, that cannot be told from a real one.
    """
    return hmac.new(key, name.encode(), hashlib.sha256).digest()[:HANDLE_BYTES]


def enroll_routes(pages: Pages, config: Config) -> list[Route]:
    """The routes of /enroll, added only when enrollment_enabled (R-ENR-1).

    The page lists no user: the name is typed, and an unknown one gets the
    same answer as a configured one, with a handle derived from a key that
    lives as long as the process.

    Args:
        pages: the templates.
        config: the configuration.

    Returns:
        The routes.
    """
    handles = {user.name: user.user_handle for user in config.users}
    unknown = secrets.token_bytes(32)

    def enroll_page(_request: Request) -> Response:
        """Show the enrollment page.

        Returns:
            The page.
        """
        return pages.render("enroll.html", {})

    async def enroll_options(request: Request) -> Response:
        """Give the options of navigator.credentials.create() (R-ENR-2).

        Args:
            request: the request, with the name typed on the page.

        Returns:
            The options.

        Raises:
            ApiError: not a valid user name.
        """
        body = await read_json(request, config.approval.origin)
        name = body.get("user")
        if not isinstance(name, str) or not USER_NAME.fullmatch(name):
            raise ApiError(code="invalid_request", message="nom d'utilisateur invalide")
        handle = handles.get(name) or _derived(unknown, name)
        return JSONResponse(creation_options(name, handle, config.approval))

    return [
        Route("/enroll", enroll_page, methods=["GET"]),
        Route("/api/enroll/options", enroll_options, methods=["POST"]),
    ]
