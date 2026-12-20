"""Enrollment of a key: options only, the service records nothing (§9.4)."""

import secrets

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from angel_service.config import Config
from angel_service.config.model import ApprovalConfig, User
from angel_service.signature.assertion import b64url_encode
from angel_service.web.http import ApiError, read_json
from angel_service.web.pages import Pages

ES256, EDDSA = -7, -8


def creation_options(user: User, approval: ApprovalConfig) -> dict[str, object]:
    """The options of navigator.credentials.create() for a user (R-ENR-2).

    Args:
        user: a configured user.
        approval: section [approval].

    Returns:
        The options; the challenge is not kept, nothing is recorded.
    """
    return {
        "challenge": b64url_encode(secrets.token_bytes(32)),
        "rp": {"id": approval.rp_id, "name": approval.rp_name},
        "user": {
            "id": b64url_encode(user.user_handle),
            "name": user.name,
            "displayName": user.name,
        },
        "pubKeyCredParams": [
            {"type": "public-key", "alg": ES256},
            {"type": "public-key", "alg": EDDSA},
        ],
        "attestation": "none",
        "authenticatorSelection": {
            "userVerification": "required",
            "residentKey": "discouraged",
        },
        "excludeCredentials": [
            {"type": "public-key", "id": b64url_encode(c.credential_id)}
            for c in user.credentials
        ],
        "timeout": approval.challenge_ttl_seconds * 1000,
    }


def enroll_routes(pages: Pages, config: Config) -> list[Route]:
    """The routes of /enroll, added only when enrollment_enabled (R-ENR-1).

    Args:
        pages: the templates.
        config: the configuration.

    Returns:
        The routes.
    """
    users = {user.name: user for user in config.users}

    async def enroll_page(_request: Request) -> Response:
        """Show the enrollment page.

        Returns:
            The page.
        """
        return pages.render("enroll.html", {"users": sorted(users)})

    async def enroll_options(request: Request) -> Response:
        """Give the options of navigator.credentials.create() (R-ENR-2).

        Args:
            request: the request, with the name of a configured user.

        Returns:
            The options.

        Raises:
            ApiError: the user is not in the configuration.
        """
        body = await read_json(request, config.approval.origin)
        user = users.get(str(body.get("user")))
        if user is None:
            raise ApiError(
                code="not_found", message="utilisateur absent de la configuration"
            )
        return JSONResponse(creation_options(user, config.approval))

    return [
        Route("/enroll", enroll_page, methods=["GET"]),
        Route("/api/enroll/options", enroll_options, methods=["POST"]),
    ]
