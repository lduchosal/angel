"""Pieces of agent.sock: health probes, state of a request, codes (T-API-5)."""

import asyncio
import re
from pathlib import Path

import pytest

from angel_service.agent.health import PERIOD, Probe
from angel_service.agent.state import request_state
from angel_service.codes import HTTP_STATUS, RESULT_ONLY
from angel_service.refusal import Refusal
from angel_service.state import Status
from angel_service.storage.records import Failure, Request

SPECIFICATION = Path(__file__).parents[2] / "doc" / "specification-service.md"
SOURCES = Path(__file__).parents[1] / "src" / "angel_service"


class Source:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False

    async def __call__(self) -> None:
        self.calls += 1
        if self.fail:
            raise Refusal(code="svn_error", message="svn a échoué")


def test_r_ops_3_probe_once_a_minute() -> None:
    source, now = Source(), [0.0]
    probe = Probe(source, monotonic=lambda: now[0])

    async def scenario() -> list[str]:
        seen = [probe.read()]
        await asyncio.sleep(0)
        seen.append(probe.read())
        now[0] = PERIOD - 1
        source.fail = True
        seen.append(probe.read())
        now[0] = PERIOD
        probe.read()
        await asyncio.sleep(0)
        seen.append(probe.read())
        return seen

    assert asyncio.run(scenario()) == ["unknown", "ok", "ok", "error"]
    assert source.calls == 2


def test_r_ops_3_probe_stopped() -> None:
    started = asyncio.Event()

    async def hangs() -> None:
        started.set()
        await asyncio.sleep(60)

    async def scenario() -> str:
        probe = Probe(hangs)
        probe.read()
        await started.wait()
        await probe.stop()
        await probe.stop()
        return probe.status

    assert asyncio.run(scenario()) == "unknown"


def _request(status: Status, **fields: object) -> Request:
    values = {
        "id": "018f3c1e-7b2a-7c4d-9e5f-0123456789ab",
        "kind": "run",
        "agent": "agent-a",
        "task": "1400",
        "reason": "raison {{ x }}",
        "status": status,
        "payload": None,
        "payload_sha256": None,
        "error": None,
        "created_at": "2026-01-15T10:00:00Z",
        "updated_at": "2026-01-15T10:00:00Z",
        "pending_at": None,
        "expires_at": None,
    }
    values.update(fields)
    return Request(**values)  # type: ignore[arg-type] -- champs du test


@pytest.mark.parametrize(
    ("status", "shown"),
    [
        (Status.APPROVED, "alice"),
        (Status.DONE, "alice"),
        (Status.FAILED, "alice"),
        (Status.REJECTED, None),
    ],
)
def test_approved_by_only_once_signed(status: Status, shown: str | None) -> None:
    request = _request(status, decided_by="alice", decision_comment="non")
    state = request_state(request, "https://approve.example.org")
    assert state["approved_by"] == shown
    assert "non" not in str(state)


def test_error_without_message_shows_its_code() -> None:
    request = _request(Status.REFUSED, error=Failure("interrupted", {"a": 1}))
    state = request_state(request, "https://approve.example.org")
    assert state["error"] == {
        "code": "interrupted",
        "message": "interrupted",
        "details": {"a": 1},
    }
    assert state["summary"] == "run en préparation"


def _section(title: str, after: str) -> str:
    text = SPECIFICATION.read_text(encoding="utf-8")
    return text[text.index(title) : text.index(after)]


def test_t_api_5_http_codes_as_specified() -> None:
    table = {}
    for status, codes in re.findall(
        r"^\| (\d{3}) \| (.*) \|$", _section("### 10.3", "### 10.4"), re.MULTILINE
    ):
        for code in re.findall(r"`([a-z_]+)`", codes):
            table[code] = int(status)
    assert table == HTTP_STATUS


def test_t_api_5_result_codes_as_specified() -> None:
    section = _section("### 10.4", "## 11.")
    rows = re.findall(r"^\| [^|]+ \| (.*) \|$", section, re.MULTILINE)
    codes = {code for row in rows for code in re.findall(r"`([a-z_]+)`", row)}
    codes.discard("details")  # the field named in the row of stale
    assert codes - set(HTTP_STATUS) == RESULT_ONLY
    assert codes & set(HTTP_STATUS) <= {"svn_error", "semaphore_error"}


def test_t_api_5_no_code_outside_the_lists() -> None:
    """R-API-6: no code outside §10.3 and §10.4."""
    patterns = (
        r'code="([a-z_]+)"',
        r'\bcode = "([a-z_]+)"',
        r'Failure\(\s*"([a-z_]+)"',
        r'== "([a-z_]+_[a-z_]+)"',
    )
    used = set()
    for path in SOURCES.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            used.update(re.findall(pattern, text))
    assert len(used) > 20
    assert used <= set(HTTP_STATUS) | RESULT_ONLY
