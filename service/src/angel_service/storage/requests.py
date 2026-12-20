"""Requests: deposit, frozen payload, transitions (§5.1, §5.3, R-STA-2, R-STA-3)."""

import dataclasses
import datetime
import sqlite3

from angel_service.clock import stamp, uuid7
from angel_service.journal import Event, Journal, Level, Subject
from angel_service.signature.canonical import canonical_bytes, sha256
from angel_service.state import IllegalTransitionError, Status, check_transition
from angel_service.storage.database import transaction
from angel_service.storage.events import change_details, record
from angel_service.storage.records import (
    SELECT_BY_ID,
    Deposit,
    DuplicatePendingError,
    Failure,
    NewRequest,
    NotPendingError,
    Request,
    TooManyPendingError,
    found,
    from_row,
)

_INSERT = (
    "INSERT INTO requests (id, kind, agent, task, reason, submission,"
    " submission_sha256, status, created_at, updated_at)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, 'preparing', ?, ?)"
)
_FREEZE = (
    "UPDATE requests SET status = 'pending', payload = ?, payload_sha256 = ?,"
    " pending_at = ?, expires_at = ?, updated_at = ?"
    " WHERE id = ? AND status = 'preparing'"
)
# From pending, to expired only once expired, elsewhere only before (R-STA-3).
_TRANSITION = (
    "UPDATE requests SET status = :end, updated_at = :now,"
    " dispatched_at = CASE :end WHEN 'running' THEN :now ELSE dispatched_at END,"
    " error_code = :code, error_details = :details, error_message = :message"
    " WHERE id = :id AND status = :start"
    " AND (:start != 'pending' OR (:end = 'expired') = (expires_at <= :now))"
)


class RequestStore:
    """Every change of a request is one transaction conditioned on its state."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        journal: Journal,
        *,
        request_ttl: datetime.timedelta,
        max_pending: int,
    ) -> None:
        """Use an open database.

        Args:
            connection: from open_database.
            journal: where events are written.
            request_ttl: life of a pending request (R-REQ-7).
            max_pending: open requests allowed per agent (R-REQ-4).
        """
        self._db = connection
        self._journal = journal
        self._ttl = request_ttl
        self._max_pending = max_pending

    def get(self, request_id: str) -> Request | None:
        """Read a request.

        Args:
            request_id: its identifier.

        Returns:
            The request, or None if it does not exist.
        """
        row = self._db.execute(SELECT_BY_ID, (request_id,)).fetchone()
        return None if row is None else from_row(row)

    def create(self, new: NewRequest, now: datetime.datetime) -> Deposit:
        """Record a deposit in ``preparing`` (R-REQ-3 to R-REQ-5).

        Args:
            new: the deposit; ``submission`` holds every field but ``reason``.
            now: the current time.

        Returns:
            The new request, or the identical one still in preparation.

        Raises:
            TooManyPendingError: the agent has too many open requests.
        """
        submission = canonical_bytes(new.submission)
        digest = sha256(submission)
        subject = Subject(agent=new.agent)
        try:
            with transaction(self._db):
                existing = self._db.execute(
                    "SELECT id FROM requests WHERE agent = ? AND status = ?"
                    " AND submission_sha256 = ?",
                    (new.agent, Status.PREPARING, digest),
                ).fetchone()
                if existing is not None:
                    return Deposit(found(self.get(existing[0])), duplicate=True)
                self._check_open_count(new.agent)
                request_id = self._insert(new, submission, now)
        except TooManyPendingError as exc:
            self._journal.emit(
                Event.REQUEST_REFUSED,
                subject,
                level=Level.WARNING,
                details={"code": exc.code},
            )
            raise
        self._journal.emit(
            Event.REQUEST_CREATED, dataclasses.replace(subject, request_id=request_id)
        )
        return Deposit(found(self.get(request_id)), duplicate=False)

    def _insert(
        self, new: NewRequest, submission: bytes, now: datetime.datetime
    ) -> str:
        """Insert a request in preparing, in the open transaction.

        Args:
            new: the deposit.
            submission: its canonical form, without ``reason``.
            now: the current time.

        Returns:
            The identifier of the new request.
        """
        request_id = str(uuid7(now))
        values = (new.kind, new.agent, new.task, new.reason, submission)
        self._db.execute(
            _INSERT,
            (request_id, *values, sha256(submission), stamp(now), stamp(now)),
        )
        details: dict[str, object] = {"kind": new.kind, "task": new.task}
        record(self._db, Event.REQUEST_CREATED, request_id, details, now)
        return request_id

    def set_pending(
        self, request_id: str, payload: object, now: datetime.datetime
    ) -> Request:
        """Freeze the payload and move to ``pending`` (R-REQ-2, R-REQ-7).

        Args:
            request_id: a request in ``preparing``.
            payload: the action built by the service from its sources.
            now: the current time; the request expires request_ttl later.

        Returns:
            The request in ``pending``.

        Raises:
            DuplicatePendingError: the agent has a pending request with the
                same payload; this one stays in ``preparing``.
            NotPendingError: the request is no longer in ``preparing``.
        """
        data = canonical_bytes(payload)
        digest = sha256(data)
        with transaction(self._db):
            duplicate = self._db.execute(
                "SELECT other.id FROM requests AS other JOIN requests AS this"
                " ON other.agent = this.agent WHERE this.id = ?"
                " AND other.status = ? AND other.payload_sha256 = ?",
                (request_id, Status.PENDING, digest),
            ).fetchone()
            if duplicate is not None:
                raise DuplicatePendingError(duplicate[0])
            times = (stamp(now), stamp(now + self._ttl), stamp(now))
            cursor = self._db.execute(_FREEZE, (data, digest, *times, request_id))
            if cursor.rowcount != 1:
                raise NotPendingError(_unchanged(request_id))
            details = change_details(Status.PREPARING, Status.PENDING, None)
            record(self._db, Event.REQUEST_STATE_CHANGED, request_id, details, now)
        return self._changed_event(request_id, Status.PREPARING, None)

    def transition(
        self,
        request_id: str,
        start: Status,
        end: Status,
        now: datetime.datetime,
        failure: Failure | None = None,
    ) -> Request:
        """Move a request from ``start`` to ``end``, if it is still in ``start``.

        Args:
            request_id: the request.
            start: the state it must be in.
            end: the new state; ``pending`` and ``approved`` have their own
                operations.
            now: the current time.
            failure: the code of §10.4, for refused, stale or failed.

        Returns:
            The request in its new state.

        Raises:
            IllegalTransitionError: not in the table of §5.3, or to pending or
                approved.
            NotPendingError: the request is not in ``start``, or its expiry
                forbids the move; nothing changed.
        """
        check_transition(start, end)
        if end in {Status.PENDING, Status.APPROVED}:
            message = f"{end} a sa propre opération"
            raise IllegalTransitionError(message)
        code = failure.code if failure else None
        parameters = {
            "end": end,
            "now": stamp(now),
            "code": code,
            "details": canonical_bytes(failure.details) if failure else None,
            "message": failure.message if failure else None,
            "id": request_id,
            "start": start,
        }
        with transaction(self._db):
            cursor = self._db.execute(_TRANSITION, parameters)
            if cursor.rowcount != 1:
                raise NotPendingError(_unchanged(request_id))
            changes = change_details(start, end, code)
            record(self._db, Event.REQUEST_STATE_CHANGED, request_id, changes, now)
        return self._changed_event(request_id, start, code)

    def expire_due(self, now: datetime.datetime) -> list[str]:
        """Move every pending request whose time is up to ``expired``.

        Args:
            now: the current time.

        Returns:
            The identifiers of the expired requests.
        """
        rows = self._db.execute(
            "SELECT id FROM requests WHERE status = ? AND expires_at <= ? ORDER BY id",
            (Status.PENDING, stamp(now)),
        ).fetchall()
        expired = []
        for (request_id,) in rows:
            self.transition(request_id, Status.PENDING, Status.EXPIRED, now)
            expired.append(request_id)
        return expired

    def _check_open_count(self, agent: str) -> None:
        """Refuse a deposit beyond max_pending_per_agent (R-REQ-4).

        Args:
            agent: the agent.

        Raises:
            TooManyPendingError: the limit is reached.
        """
        (count,) = self._db.execute(
            "SELECT count(*) FROM requests WHERE agent = ? AND status IN (?, ?)",
            (agent, Status.PREPARING, Status.PENDING),
        ).fetchone()
        if count >= self._max_pending:
            message = f"{count} demandes ouvertes, limite {self._max_pending}"
            raise TooManyPendingError(message)

    def _changed_event(
        self, request_id: str, start: Status, code: str | None
    ) -> Request:
        """Write the state change to the journal, after the commit.

        Args:
            request_id: the request.
            start: previous state.
            code: the code of §10.4, if any.

        Returns:
            The request in its new state.
        """
        request = found(self.get(request_id))
        details = change_details(start, request.status, code)
        subject = Subject(request_id=request_id, agent=request.agent)
        self._journal.emit(Event.REQUEST_STATE_CHANGED, subject, details=details)
        return request


def _unchanged(request_id: str) -> str:
    """Explain an operation abandoned because no row changed (R-STA-2).

    Args:
        request_id: the request.

    Returns:
        The message.
    """
    return f"demande {request_id} : état inattendu, rien n'a changé"
