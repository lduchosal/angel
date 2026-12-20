"""Writes of an execution in progress: its task and its result (§6.3)."""

import datetime
import sqlite3

from angel_service.clock import stamp
from angel_service.journal import Event
from angel_service.signature.canonical import canonical_bytes
from angel_service.storage.database import transaction
from angel_service.storage.events import record
from angel_service.storage.records import NotPendingError


def record_task(
    connection: sqlite3.Connection,
    request_id: str,
    task_id: int,
    now: datetime.datetime,
) -> None:
    """Keep the number of the task created, once (§6.3, step 4).

    Args:
        connection: the database.
        request_id: a running request without task.
        task_id: the task of Semaphore.
        now: the current time.

    Raises:
        NotPendingError: not running, or a task already recorded.
    """
    with transaction(connection):
        cursor = connection.execute(
            "UPDATE requests SET task_id = ?, updated_at = ?"
            " WHERE id = ? AND status = 'running' AND task_id IS NULL",
            (task_id, stamp(now), request_id),
        )
        if cursor.rowcount != 1:
            message = f"demande {request_id} : tâche non enregistrable"
            raise NotPendingError(message)
        details: dict[str, object] = {"task_id": task_id}
        record(connection, Event.EXECUTION_DISPATCHED, request_id, details, now)


def write_result(
    connection: sqlite3.Connection,
    request_id: str,
    result: dict[str, object],
    now: datetime.datetime,
) -> None:
    """Write the result of a running request, before its last transition.

    Args:
        connection: the database.
        request_id: a running request.
        result: ``task_id``, ``semaphore_status`` and ``warnings``.
        now: the current time.

    Raises:
        NotPendingError: the request is not running.
    """
    with transaction(connection):
        cursor = connection.execute(
            "UPDATE requests SET result = ?, updated_at = ?"
            " WHERE id = ? AND status = 'running'",
            (canonical_bytes(result), stamp(now), request_id),
        )
        if cursor.rowcount != 1:
            message = f"demande {request_id} : résultat non enregistrable"
            raise NotPendingError(message)


def read_submission(connection: sqlite3.Connection, request_id: str) -> bytes:
    """The canonical deposit of a request, without ``reason``.

    Args:
        connection: the database.
        request_id: the request.

    Returns:
        Its bytes, as recorded.

    Raises:
        LookupError: no such request.
    """
    row = connection.execute(
        "SELECT submission FROM requests WHERE id = ?", (request_id,)
    ).fetchone()
    if row is None:
        message = "demande disparue"
        raise LookupError(message)
    return bytes(row[0])
