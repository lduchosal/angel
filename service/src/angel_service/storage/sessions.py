"""Sessions of the humans: only the fingerprint of the cookie is stored (R-SES-3)."""

import dataclasses
import datetime
import hashlib
import secrets
import sqlite3

from angel_service.clock import stamp
from angel_service.signature.assertion import (
    SignatureInvalidError,
    b64url_decode,
    b64url_encode,
)

TOKEN_BYTES = 32


@dataclasses.dataclass(frozen=True)
class Session:
    """A valid session: its human and the fingerprint of its cookie."""

    user: str
    token_sha256: bytes


def token_sha256(token: str) -> bytes | None:
    """Fingerprint of a cookie value.

    Args:
        token: the value of the cookie.

    Returns:
        SHA-256 of its 32 bytes, or None if it is not a token.
    """
    try:
        raw = b64url_decode(token)
    except SignatureInvalidError:
        return None
    return hashlib.sha256(raw).digest() if len(raw) == TOKEN_BYTES else None


def open_session(
    connection: sqlite3.Connection,
    user: str,
    now: datetime.datetime,
    ttl: datetime.timedelta,
) -> str:
    """Create a session.

    Args:
        connection: inside a transaction.
        user: the human who logged in.
        now: the current time.
        ttl: session_ttl_seconds.

    Returns:
        The value of the cookie: 32 random bytes in base64url.
    """
    raw = secrets.token_bytes(TOKEN_BYTES)
    connection.execute(
        "INSERT INTO sessions (token_sha256, user, created_at, expires_at)"
        " VALUES (?, ?, ?, ?)",
        (hashlib.sha256(raw).digest(), user, stamp(now), stamp(now + ttl)),
    )
    return b64url_encode(raw)


def find_session(
    connection: sqlite3.Connection, token: str, now: datetime.datetime
) -> Session | None:
    """Find the valid session of a cookie.

    Args:
        connection: the database.
        token: the value of the cookie.
        now: the current time.

    Returns:
        The session, or None if unknown or expired.
    """
    digest = token_sha256(token)
    if digest is None:
        return None
    row = connection.execute(
        "SELECT user FROM sessions WHERE token_sha256 = ? AND expires_at > ?",
        (digest, stamp(now)),
    ).fetchone()
    return None if row is None else Session(row[0], digest)


def close_session(connection: sqlite3.Connection, session: Session) -> None:
    """Delete a session (logout).

    Args:
        connection: the database.
        session: the session.
    """
    connection.execute(
        "DELETE FROM sessions WHERE token_sha256 = ?", (session.token_sha256,)
    )
