"""Rows of the events table, written in the transaction of their change (R-DB-3)."""

import datetime
import sqlite3

from angel_service.clock import stamp
from angel_service.journal import Event
from angel_service.signature.canonical import canonical_bytes


def record(
    connection: sqlite3.Connection,
    event: Event,
    request_id: str,
    details: dict[str, object],
    now: datetime.datetime,
) -> None:
    """Insert a row in the events table, in the open transaction.

    Args:
        connection: inside a transaction.
        event: the event.
        request_id: the request.
        details: its fields, without any secret (R-LOG-3).
        now: the current time.
    """
    connection.execute(
        "INSERT INTO events (ts, event, request_id, details) VALUES (?, ?, ?, ?)",
        (stamp(now), event, request_id, canonical_bytes(details)),
    )


def change_details(start: str, end: str, code: str | None) -> dict[str, object]:
    """Describe a state change.

    Args:
        start: previous state.
        end: new state.
        code: the code of §10.4, if any.

    Returns:
        ``from``, ``to``, and ``code`` when there is one.
    """
    details: dict[str, object] = {"from": start, "to": end}
    if code is not None:
        details["code"] = code
    return details
