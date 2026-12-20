"""Dates, UUID version 7 and the JSON journal (§5.1, R-LOG-1)."""

import datetime
import io
import json
import uuid

import pytest

from angel_service.clock import stamp, utc_now, uuid7
from angel_service.journal import Event, Journal, Level, Subject


def test_dates_rfc_3339_utc_to_the_second() -> None:
    paris = datetime.timezone(datetime.timedelta(hours=1))
    moment = datetime.datetime(2026, 1, 15, 11, 0, 0, 999_999, tzinfo=paris)
    assert stamp(moment) == "2026-01-15T10:00:00Z"


def test_dates_need_a_time_zone() -> None:
    with pytest.raises(ValueError, match="fuseau"):
        stamp(datetime.datetime(2026, 1, 15))  # noqa: DTZ001 -- cas testé


def test_utc_now_to_the_second() -> None:
    now = utc_now()
    assert now.microsecond == 0
    assert now.tzinfo is datetime.UTC


def test_uuid_version_7() -> None:
    moment = datetime.datetime(2026, 1, 15, 10, 0, 0, tzinfo=datetime.UTC)
    first, second = uuid7(moment), uuid7(moment)
    assert first != second
    assert first.version == 7
    assert first.variant == uuid.RFC_4122
    assert first.int >> 80 == int(moment.timestamp() * 1000)


def test_r_log_1_one_json_line_per_event() -> None:
    stream = io.StringIO()
    journal = Journal(stream)
    journal.emit(
        Event.APPROVAL_REFUSED,
        Subject(request_id="r1", agent="agent-a", user="alice"),
        level=Level.WARNING,
        details={"reason": "origine différente"},
    )
    journal.emit(Event.SERVICE_STARTED)
    first, second = (json.loads(line) for line in stream.getvalue().splitlines())
    assert set(first) == {
        "ts",
        "level",
        "event",
        "request_id",
        "agent",
        "user",
        "details",
    }
    assert first["level"] == "warning"
    assert first["event"] == "approval.refused"
    assert (first["request_id"], first["agent"], first["user"]) == (
        "r1",
        "agent-a",
        "alice",
    )
    assert first["details"] == {"reason": "origine différente"}
    assert second == {**second, "level": "info", "request_id": None, "details": {}}
    assert "différente" in stream.getvalue()


def test_r_log_1_standard_output(capsys) -> None:
    Journal().emit(Event.SERVICE_STOPPED)
    assert json.loads(capsys.readouterr().out)["event"] == "service.stopped"


R_LOG_2 = {
    "service.started",
    "service.stopped",
    "request.created",
    "request.refused",
    "request.state_changed",
    "approval.verified",
    "approval.refused",
    "login.succeeded",
    "login.failed",
    "execution.dispatched",
    "execution.finished",
    "recovery.action",
}


def test_r_log_2_events_of_the_specification() -> None:
    assert {str(event) for event in Event} <= R_LOG_2
