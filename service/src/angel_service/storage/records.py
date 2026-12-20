"""Requests as stored, and the refusals of the store."""

import dataclasses

from angel_service.signature.canonical import load_canonical
from angel_service.state import Status

# Every query read by from_row selects these columns, in this order.
SELECT_BY_ID = (
    "SELECT id, kind, agent, task, reason, status, payload, payload_sha256,"
    " error_code, error_details, created_at, updated_at, pending_at, expires_at,"
    " decided_by, decision_comment, error_message, dispatched_at, task_id, result FROM requests WHERE id = ?"
)


class StoreError(Exception):
    """An operation refused by the store, with its code of §10.3."""

    code = "invalid_request"


class TooManyPendingError(StoreError):
    """The agent already has max_pending_per_agent open requests (R-REQ-4)."""

    code = "too_many_pending"


class NotPendingError(StoreError):
    """The request is no longer in the starting state: nothing done (R-STA-2)."""

    code = "not_pending"


class NotFoundError(StoreError):
    """No such request, or not visible to the caller (R-API-1)."""

    code = "not_found"


class PayloadMismatchError(StoreError):
    """The page shows another payload than the stored one (R-SIG-3)."""

    code = "payload_mismatch"


class DuplicatePendingError(StoreError):
    """The agent has a pending request with the same payload (R-REQ-3)."""

    code = "duplicate_pending"

    def __init__(self, existing: str) -> None:
        """Name the existing request.

        Args:
            existing: its identifier.
        """
        super().__init__(f"demande identique en attente : {existing}")
        self.existing = existing


@dataclasses.dataclass(frozen=True)
class NewRequest:
    """A deposit, before preparation."""

    kind: str
    agent: str
    task: str
    reason: str
    submission: dict[str, object]


@dataclasses.dataclass(frozen=True)
class Failure:
    """Code of §10.3 or §10.4, its details and message, for refused, stale or failed."""

    code: str
    details: dict[str, object] = dataclasses.field(default_factory=dict)
    message: str | None = None


@dataclasses.dataclass(frozen=True)
class Request:
    """A request as stored."""

    id: str
    kind: str
    agent: str
    task: str
    reason: str
    status: Status
    payload: bytes | None
    payload_sha256: bytes | None
    error: Failure | None
    created_at: str
    updated_at: str
    pending_at: str | None
    expires_at: str | None
    decided_by: str | None = None
    decision_comment: str | None = None
    dispatched_at: str | None = None
    task_id: int | None = None
    result: dict[str, object] | None = None


@dataclasses.dataclass(frozen=True)
class Deposit:
    """Result of a deposit: the request, and whether it already existed."""

    request: Request
    duplicate: bool


def found(request: Request | None) -> Request:
    """Return a request read in the same transaction as its write.

    Args:
        request: the request read.

    Returns:
        The request.

    Raises:
        LookupError: it vanished, which the triggers forbid.
    """
    if request is None:
        message = "demande disparue"
        raise LookupError(message)
    return request


def _text(value: object) -> str | None:
    """A nullable TEXT column.

    Args:
        value: the column.

    Returns:
        The text, or None.
    """
    return value if isinstance(value, str) else None


def _blob(value: object) -> bytes | None:
    """A nullable BLOB column.

    Args:
        value: the column.

    Returns:
        The bytes, or None.
    """
    return value if isinstance(value, bytes) else None


def _object(value: object) -> dict[str, object] | None:
    """A nullable BLOB column holding a canonical JSON object.

    Args:
        value: the column.

    Returns:
        The object, or None.
    """
    loaded = load_canonical(value) if isinstance(value, bytes) else None
    return loaded if isinstance(loaded, dict) else None


def from_row(row: tuple[object, ...]) -> Request:
    """Build a request from a row of SELECT_BY_ID.

    Args:
        row: the row.

    Returns:
        The request.
    """
    rid, kind, agent, task, reason, status, payload, digest, code, details = row[:10]
    created_at, updated_at, pending_at, expires_at, decided_by, comment = row[10:16]
    message, dispatched_at, task_id, result = row[16:20]
    failure = None
    if isinstance(code, str) and isinstance(details, bytes):
        failure = Failure(code, _object(details) or {}, _text(message))
    return Request(
        id=str(rid),
        kind=str(kind),
        agent=str(agent),
        task=str(task),
        reason=str(reason),
        status=Status(str(status)),
        payload=_blob(payload),
        payload_sha256=_blob(digest),
        error=failure,
        created_at=str(created_at),
        updated_at=str(updated_at),
        pending_at=_text(pending_at),
        expires_at=_text(expires_at),
        decided_by=_text(decided_by),
        decision_comment=_text(comment),
        dispatched_at=_text(dispatched_at),
        task_id=task_id if isinstance(task_id, int) else None,
        result=_object(result),
    )


def unchanged(request_id: str) -> str:
    """Explain an operation abandoned because no row changed (R-STA-2).

    Args:
        request_id: the request.

    Returns:
        The message.
    """
    return f"demande {request_id} : état inattendu, rien n'a changé"
