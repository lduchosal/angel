"""The lists of the page (§11.1) and of an agent (R-API-4)."""

import sqlite3

from angel_service.storage.records import Request, from_row

FINISHED_SHOWN = 100

# Pending first, oldest at the top; then the other open requests; then the
# 100 last finished ones, newest at the top.
_LIST = (
    "SELECT id, kind, agent, task, reason, status, payload, payload_sha256,"
    " error_code, error_details, created_at, updated_at, pending_at, expires_at,"
    " decided_by, decision_comment, error_message, dispatched_at, task_id, result"
    " FROM requests WHERE status IN ('preparing', 'pending', 'approved', 'running')"
    " OR id IN (SELECT id FROM requests WHERE status NOT IN"
    " ('preparing', 'pending', 'approved', 'running')"
    " ORDER BY updated_at DESC, rowid DESC LIMIT ?)"
    " ORDER BY CASE status WHEN 'pending' THEN 0"
    " WHEN 'preparing' THEN 1 WHEN 'approved' THEN 1 WHEN 'running' THEN 1"
    " ELSE 2 END,"
    " CASE WHEN status = 'pending' THEN created_at END ASC,"
    " CASE WHEN status = 'pending' THEN rowid END ASC,"
    " updated_at DESC, rowid DESC"
)


def human_list(connection: sqlite3.Connection) -> list[Request]:
    """Every open request, then the 100 last finished ones.

    Args:
        connection: the database.

    Returns:
        The requests, in the order of the page.
    """
    return [from_row(row) for row in connection.execute(_LIST, (FINISHED_SHOWN,))]


FINISHED_FOR_AGENT = 50

_AGENT_OPEN = (
    "SELECT id, kind, agent, task, reason, status, payload, payload_sha256,"
    " error_code, error_details, created_at, updated_at, pending_at, expires_at,"
    " decided_by, decision_comment, error_message, dispatched_at, task_id, result"
    " FROM requests WHERE agent = ?"
    " AND status IN ('preparing', 'pending', 'approved', 'running')"
    " ORDER BY created_at DESC, rowid DESC"
)
_AGENT_FINISHED = (
    "SELECT id, kind, agent, task, reason, status, payload, payload_sha256,"
    " error_code, error_details, created_at, updated_at, pending_at, expires_at,"
    " decided_by, decision_comment, error_message, dispatched_at, task_id, result"
    " FROM requests WHERE agent = ?"
    " AND status NOT IN ('preparing', 'pending', 'approved', 'running')"
    " ORDER BY updated_at DESC, rowid DESC LIMIT ?"
)


def agent_list(connection: sqlite3.Connection, agent: str) -> list[Request]:
    """The requests of one agent: open ones, then the 50 last finished (R-API-4).

    Args:
        connection: the database.
        agent: the agent; the others' requests are never read (R-API-1).

    Returns:
        The requests, newest first in each group.
    """
    rows = connection.execute(_AGENT_OPEN, (agent,)).fetchall()
    rows += connection.execute(_AGENT_FINISHED, (agent, FINISHED_FOR_AGENT)).fetchall()
    return [from_row(row) for row in rows]
