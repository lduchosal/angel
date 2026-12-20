"""The transition table of §5.3: any other transition is forbidden (R-STA-1)."""

import enum


class Status(enum.StrEnum):
    """State of a request."""

    PREPARING = "preparing"
    PENDING = "pending"
    APPROVED = "approved"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    UNKNOWN = "unknown"
    REFUSED = "refused"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    STALE = "stale"


TRANSITIONS: frozenset[tuple[Status, Status]] = frozenset(
    {
        (Status.PREPARING, Status.PENDING),
        (Status.PREPARING, Status.REFUSED),
        (Status.PREPARING, Status.CANCELLED),
        (Status.PENDING, Status.APPROVED),
        (Status.PENDING, Status.REJECTED),
        (Status.PENDING, Status.CANCELLED),
        (Status.PENDING, Status.EXPIRED),
        (Status.PENDING, Status.STALE),
        (Status.APPROVED, Status.STALE),
        (Status.APPROVED, Status.FAILED),
        (Status.APPROVED, Status.RUNNING),
        (Status.RUNNING, Status.DONE),
        (Status.RUNNING, Status.FAILED),
        (Status.RUNNING, Status.UNKNOWN),
    }
)

FINAL: frozenset[Status] = frozenset(Status) - {start for start, _ in TRANSITIONS}


class IllegalTransitionError(ValueError):
    """A transition absent from the table of §5.3."""


def check_transition(start: Status, end: Status) -> None:
    """Refuse a transition that §5.3 does not list (R-STA-1).

    Args:
        start: current state.
        end: requested state.

    Raises:
        IllegalTransitionError: the transition is not in the table.
    """
    if (start, end) not in TRANSITIONS:
        message = f"transition interdite : {start} → {end}"
        raise IllegalTransitionError(message)
