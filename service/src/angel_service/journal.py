"""Event journal: one JSON line per event on standard output (R-LOG-1, R-LOG-2).

Never pass a token, a cookie, a diff or a value of extra_vars here (R-LOG-3).
"""

import dataclasses
import enum
import json
import sys
from typing import TextIO

from angel_service.clock import stamp, utc_now


class Event(enum.StrEnum):
    """Events of R-LOG-2; each lot adds those it writes."""

    SERVICE_STARTED = "service.started"
    SERVICE_STOPPED = "service.stopped"
    REQUEST_CREATED = "request.created"
    REQUEST_REFUSED = "request.refused"
    REQUEST_STATE_CHANGED = "request.state_changed"
    APPROVAL_VERIFIED = "approval.verified"
    APPROVAL_REFUSED = "approval.refused"
    LOGIN_SUCCEEDED = "login.succeeded"
    LOGIN_FAILED = "login.failed"
    EXECUTION_DISPATCHED = "execution.dispatched"
    EXECUTION_FINISHED = "execution.finished"
    RECOVERY_ACTION = "recovery.action"


class Level(enum.StrEnum):
    """Severity of an event."""

    INFO = "info"
    WARNING = "warning"


@dataclasses.dataclass(frozen=True)
class Subject:
    """Who and what an event concerns."""

    request_id: str | None = None
    agent: str | None = None
    user: str | None = None


class Journal:
    """Writes events, one JSON object per line."""

    def __init__(self, stream: TextIO | None = None) -> None:
        """Write to ``stream``, standard output by default.

        Args:
            stream: where to write.
        """
        self._stream = stream if stream is not None else sys.stdout

    def emit(
        self,
        event: Event,
        subject: Subject | None = None,
        *,
        level: Level = Level.INFO,
        details: dict[str, object] | None = None,
    ) -> None:
        """Write one event.

        Args:
            event: the event.
            subject: the request, agent and human concerned, if any.
            level: its severity.
            details: other fields, without any secret (R-LOG-3).
        """
        subject = subject or Subject()
        line = {
            "ts": stamp(utc_now()),
            "level": str(level),
            "event": str(event),
            "request_id": subject.request_id,
            "agent": subject.agent,
            "user": subject.user,
            "details": details or {},
        }
        self._stream.write(json.dumps(line, ensure_ascii=False, sort_keys=True))
        self._stream.write("\n")
        self._stream.flush()
