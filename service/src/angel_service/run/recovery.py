"""Recovery at start, before the sockets open (§8, R-REC-1)."""

import dataclasses
import datetime
import sqlite3

from angel_service.journal import Event, Subject
from angel_service.run.execute import Runs
from angel_service.state import Status
from angel_service.storage.records import Failure

RESUME_WITHIN = datetime.timedelta(seconds=300)

_OPEN = (
    "SELECT requests.id, requests.agent, requests.kind, requests.status,"
    " requests.expires_at, approvals.approved_at"
    " FROM requests LEFT JOIN approvals ON approvals.request_id = requests.id"
    " WHERE requests.status IN ('preparing', 'pending', 'approved', 'running')"
    " ORDER BY requests.rowid"
)


@dataclasses.dataclass(frozen=True)
class Open:
    """A request left open by the last stop."""

    id: str
    agent: str
    kind: str
    status: Status
    expires_at: str | None
    approved_at: str | None


def open_requests(connection: sqlite3.Connection) -> list[Open]:
    """Every request not finished, with its expiry and its signature time.

    Args:
        connection: the database.

    Returns:
        The requests, oldest first.
    """
    return [
        Open(row[0], row[1], row[2], Status(row[3]), row[4], row[5])
        for row in connection.execute(_OPEN)
    ]


async def recover(runs: Runs) -> int:
    """Settle or take up every request left open by the last stop.

    Args:
        runs: the executions; resumed ones go on in the background.

    Returns:
        The number of requests acted upon.
    """
    context = runs.context
    now = context.clock()
    found = await context.worker.run(open_requests, context.worker.connection)
    acted = 0
    for request in found:
        action: str | None
        if request.status == Status.RUNNING:
            action = _running(runs, request)
        else:
            action = await _SETTLE[request.status](runs, request, now)
        if action is None:
            continue
        acted += 1
        details: dict[str, object] = {"from": request.status.value, "action": action}
        subject = Subject(request_id=request.id, agent=request.agent)
        context.journal.emit(Event.RECOVERY_ACTION, subject, details=details)
    return acted


def _parsed(stamp: str | None) -> datetime.datetime | None:
    """A stamp of the database, as a time.

    Args:
        stamp: RFC 3339, or None.

    Returns:
        The time, or None.
    """
    return datetime.datetime.fromisoformat(stamp) if stamp else None


INTERRUPTED = Failure("interrupted", {}, "service arrêté pendant le traitement")


async def _preparing(runs: Runs, request: Open, now: datetime.datetime) -> str | None:
    """A preparation cut short: refused (T-REQ-3).

    Args:
        runs: the executions.
        request: the open request.
        now: the current time.

    Returns:
        The action taken.
    """
    context = runs.context
    await context.worker.run(
        context.store.transition,
        request.id,
        Status.PREPARING,
        Status.REFUSED,
        now,
        INTERRUPTED,
    )
    return "refused"


async def _pending(runs: Runs, request: Open, now: datetime.datetime) -> str | None:
    """A request waiting for its signature: expired if its time is up.

    Args:
        runs: the executions.
        request: the open request.
        now: the current time.

    Returns:
        The action taken, or None while it may still be signed.
    """
    expires = _parsed(request.expires_at)
    if expires is None or expires > now:
        return None
    await runs.context.worker.run(runs.context.store.expire_due, now)
    return "expired"


async def _approved(runs: Runs, request: Open, now: datetime.datetime) -> str | None:
    """A signed request not yet dispatched: executed if signed lately.

    Args:
        runs: the executions.
        request: the open request.
        now: the current time.

    Returns:
        The action taken.
    """
    signed = _parsed(request.approved_at)
    if signed is not None and now - signed <= RESUME_WITHIN:
        runs.approved(request.id)
        return "resumed"
    context = runs.context
    await context.worker.run(
        context.store.transition,
        request.id,
        Status.APPROVED,
        Status.FAILED,
        now,
        INTERRUPTED,
    )
    return "failed"


def _running(runs: Runs, request: Open) -> str:
    """A dispatched request: never sent again (R-REC-4).

    A run is followed, its task searched first if unrecorded; each commit
    a merge began is searched in svn log.

    Args:
        runs: the executions.
        request: the open request.

    Returns:
        The action taken.
    """
    runs.resume(request.id)
    return "followed" if request.kind == "run" else "searched"


# The table of R-REC-1, by state; running requests are taken up by _running.
_SETTLE = {
    Status.PREPARING: _preparing,
    Status.PENDING: _pending,
    Status.APPROVED: _approved,
}
