"""States of a request and their transitions (§5.3)."""

from angel_service.state.transitions import (
    FINAL,
    TRANSITIONS,
    IllegalTransitionError,
    Status,
    check_transition,
)

__all__ = [
    "FINAL",
    "TRANSITIONS",
    "IllegalTransitionError",
    "Status",
    "check_transition",
]
