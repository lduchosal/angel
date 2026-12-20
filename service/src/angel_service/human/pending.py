"""A request that a human may still sign or refuse: pending and not expired."""

import dataclasses
import datetime
import sqlite3

from angel_service.clock import stamp
from angel_service.state import Status
from angel_service.storage.records import NotFoundError, NotPendingError


@dataclasses.dataclass(frozen=True)
class Signable:
    """A pending request, read in the transaction."""

    agent: str
    payload_sha256: bytes


def signable(
    connection: sqlite3.Connection, request_id: str, now: datetime.datetime
) -> Signable:
    """Read a request that is pending and not expired (R-SIG-5 point 12, R-STA-3).

    Args:
        connection: the database, usually inside a transaction.
        request_id: the request.
        now: the current time.

    Returns:
        Its agent and payload fingerprint.

    Raises:
        NotFoundError: no such request.
        NotPendingError: not pending, or expired.
    """
    row = connection.execute(
        "SELECT agent, status, expires_at, payload_sha256 FROM requests WHERE id = ?",
        (request_id,),
    ).fetchone()
    if row is None:
        message = "demande inconnue"
        raise NotFoundError(message)
    agent, status, expires_at, digest = row
    if status != Status.PENDING or expires_at <= stamp(now):
        message = "la demande n'est plus en attente de signature"
        raise NotPendingError(message)
    return Signable(agent, digest)


def leave_pending(
    connection: sqlite3.Connection,
    request_id: str,
    end: Status,
    now: datetime.datetime,
    decision: tuple[str, str | None],
) -> None:
    """Leave pending, in the open transaction, only before expiry (R-STA-2).

    Who decided, and the comment of a rejection, are written on the request
    in the same statement.

    Args:
        connection: inside a transaction.
        request_id: the request.
        end: approved or rejected.
        now: the current time.
        decision: the human who decided, and the comment, if any.

    Raises:
        NotPendingError: the request changed meanwhile.
    """
    cursor = connection.execute(
        "UPDATE requests SET status = ?, updated_at = ?, decided_by = ?,"
        " decision_comment = ?"
        " WHERE id = ? AND status = 'pending' AND expires_at > ?",
        (end, stamp(now), *decision, request_id, stamp(now)),
    )
    if cursor.rowcount != 1:
        message = "la demande a changé pendant l'opération"
        raise NotPendingError(message)
