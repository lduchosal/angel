"""Journal of angel-mcp: one JSON line per event on standard output (R-MCP-28)."""

import datetime
import enum
import json
import sys
from typing import TextIO


class Event(enum.StrEnum):
    """The events of R-MCP-28."""

    STARTED = "mcp.started"
    STOPPED = "mcp.stopped"
    AUTH_REFUSED = "auth.refused"
    CALL_FINISHED = "call.finished"


class Journal:
    """Writes events; never tokens, digests, reasons, variables or logs (R-MCP-29)."""

    def __init__(self, stream: TextIO | None = None) -> None:
        """Write to ``stream``, standard output by default.

        Args:
            stream: where to write.
        """
        self._stream = stream if stream is not None else sys.stdout

    def emit(
        self, event: Event, *, level: str = "info", **fields: str | int | None
    ) -> None:
        """Write one event.

        Args:
            event: the event.
            level: info or warning.
            fields: agent, tool or route, request_id, code, duration_ms, or
                the reason of a refusal.
        """
        stamp = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = {"ts": stamp, "level": level, "event": str(event)} | fields
        self._stream.write(json.dumps(line, ensure_ascii=False) + "\n")
        self._stream.flush()
