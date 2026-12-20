"""WebAuthn challenges bound to a request, or to a login (R-SIG-1, R-SES-1).

The two domain strings differ, so a login signature can never be used as an approval.
"""

import hashlib
import secrets
import uuid

APPROVAL_DOMAIN = b"angel-approval-v1\x00"
LOGIN_DOMAIN = b"angel-login-v1\x00"
NONCE_BYTES = 32
DIGEST_BYTES = 32


def new_nonce() -> bytes:
    """Draw a fresh nonce.

    Returns:
        32 random bytes.
    """
    return secrets.token_bytes(NONCE_BYTES)


def approval_challenge(
    request_id: uuid.UUID, payload_sha256: bytes, nonce: bytes
) -> bytes:
    """Compute the challenge that approves one request (R-SIG-1).

    Args:
        request_id: the request, as its 16 bytes.
        payload_sha256: raw fingerprint of the canonical payload.
        nonce: 32 random bytes.

    Returns:
        SHA-256("angel-approval-v1" || 0x00 || id || payload_sha256 || nonce).

    Raises:
        ValueError: fingerprint or nonce of the wrong length.
    """
    if len(payload_sha256) != DIGEST_BYTES or len(nonce) != NONCE_BYTES:
        message = "empreinte et nonce de 32 octets attendus"
        raise ValueError(message)
    return hashlib.sha256(
        APPROVAL_DOMAIN + request_id.bytes + payload_sha256 + nonce
    ).digest()


def login_challenge(nonce: bytes) -> bytes:
    """Compute a login challenge (R-SES-1).

    Args:
        nonce: 32 random bytes.

    Returns:
        SHA-256("angel-login-v1" || 0x00 || nonce).

    Raises:
        ValueError: nonce of the wrong length.
    """
    if len(nonce) != NONCE_BYTES:
        message = "nonce de 32 octets attendu"
        raise ValueError(message)
    return hashlib.sha256(LOGIN_DOMAIN + nonce).digest()
