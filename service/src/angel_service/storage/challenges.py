"""Stored challenges: one use, limited life (R-SIG-2, R-SES-7, R-DB-3)."""

import dataclasses
import datetime
import hmac
import sqlite3

from angel_service.clock import stamp

LOGIN_PER_ADDRESS = 20


@dataclasses.dataclass(frozen=True)
class Challenge:
    """A challenge as stored."""

    challenge: bytes
    nonce: bytes
    user: str | None
    expires_at: str


def add_login(
    connection: sqlite3.Connection,
    challenge: bytes,
    nonce: bytes,
    client_address: str,
    expires: datetime.datetime,
) -> None:
    """Store a login challenge; keep the 20 newest valid ones of this address.

    Call inside a transaction.

    Args:
        connection: inside a transaction.
        challenge: the login challenge.
        nonce: its nonce.
        client_address: from X-Real-IP (R-SES-6).
        expires: its end of life.
    """
    connection.execute(
        "INSERT INTO challenges (challenge, purpose, nonce, client_address,"
        " expires_at) VALUES (?, 'login', ?, ?, ?)",
        (challenge, nonce, client_address, stamp(expires)),
    )
    connection.execute(
        "DELETE FROM challenges WHERE purpose = 'login' AND client_address = ?"
        " AND rowid NOT IN (SELECT rowid FROM challenges WHERE purpose = 'login'"
        " AND client_address = ? ORDER BY rowid DESC LIMIT ?)",
        (client_address, client_address, LOGIN_PER_ADDRESS),
    )


@dataclasses.dataclass(frozen=True)
class Binding:
    """What an approval challenge is valid for: R-SIG-2."""

    request_id: str
    user: str
    session_sha256: bytes


def add_approval(
    connection: sqlite3.Connection,
    challenge: Challenge,
    binding: Binding,
) -> None:
    """Store an approval challenge, bound to a request, a user and a session.

    Args:
        connection: inside a transaction.
        challenge: the challenge, its nonce and its end of life.
        binding: the request, the human and the session.
    """
    connection.execute(
        "INSERT INTO challenges (challenge, purpose, nonce, request_id, user,"
        " session_sha256, expires_at) VALUES (?, 'approval', ?, ?, ?, ?, ?)",
        (
            challenge.challenge,
            challenge.nonce,
            binding.request_id,
            binding.user,
            binding.session_sha256,
            challenge.expires_at,
        ),
    )


def take_login(
    connection: sqlite3.Connection, client_address: str, received: bytes
) -> Challenge | None:
    """Find the login challenge of this address equal to ``received``; delete it.

    Args:
        connection: inside a transaction.
        client_address: from X-Real-IP.
        received: the challenge of clientDataJSON.

    Returns:
        The challenge, or None if none matches.
    """
    rows = connection.execute(
        "SELECT challenge, nonce, user, expires_at FROM challenges"
        " WHERE purpose = 'login' AND client_address = ?",
        (client_address,),
    ).fetchall()
    found = _match(rows, received)
    if found is not None:
        connection.execute(
            "DELETE FROM challenges WHERE challenge = ?", (found.challenge,)
        )
    return found


def take_approval(
    connection: sqlite3.Connection, binding: Binding, received: bytes
) -> Challenge | None:
    """Delete every approval challenge of this request and session (R-SIG-2).

    The first attempt consumes them, whether it succeeds or not.

    Args:
        connection: inside a transaction.
        binding: the request and the session; the user is checked by the
            caller.
        received: the challenge of clientDataJSON.

    Returns:
        The one equal to ``received``, or None.
    """
    keys = (binding.request_id, binding.session_sha256)
    rows = connection.execute(
        "SELECT challenge, nonce, user, expires_at FROM challenges WHERE"
        " purpose = 'approval' AND request_id = ? AND session_sha256 = ?",
        keys,
    ).fetchall()
    connection.execute(
        "DELETE FROM challenges WHERE"
        " purpose = 'approval' AND request_id = ? AND session_sha256 = ?",
        keys,
    )
    return _match(rows, received)


def purge(connection: sqlite3.Connection, now: datetime.datetime) -> None:
    """Delete expired challenges and sessions (R-DB-3).

    Args:
        connection: inside a transaction.
        now: the current time.
    """
    connection.execute("DELETE FROM challenges WHERE expires_at <= ?", (stamp(now),))
    connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (stamp(now),))


def _match(
    rows: list[tuple[bytes, bytes, str | None, str]], received: bytes
) -> Challenge | None:
    """Compare in constant time (R-SIG-5, point 4).

    Args:
        rows: stored challenges.
        received: the challenge of clientDataJSON.

    Returns:
        The equal one, or None.
    """
    found = None
    for challenge, nonce, user, expires_at in rows:
        if hmac.compare_digest(challenge, received):
            found = Challenge(challenge, nonce, user, expires_at)
    return found
