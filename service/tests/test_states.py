"""Transitions of §5.3: every pair of states, in Python and in SQLite (T-STA-1)."""

import datetime
import itertools
import sqlite3

import pytest

from angel_service.state import (
    FINAL,
    TRANSITIONS,
    IllegalTransitionError,
    Status,
    check_transition,
)
from angel_service.storage.requests import RequestStore

PAIRS = list(itertools.product(Status, Status))
FORBIDDEN = [pair for pair in PAIRS if pair not in TRANSITIONS]
ALLOWED = sorted(TRANSITIONS)


def _ids(pair: tuple[Status, Status]) -> str:
    return f"{pair[0]}-{pair[1]}"


def test_t_sta_1_table_of_the_specification() -> None:
    assert len(TRANSITIONS) == 14
    assert len(FORBIDDEN) == 12 * 12 - 14
    assert set(FINAL) == {
        Status.REFUSED,
        Status.REJECTED,
        Status.CANCELLED,
        Status.EXPIRED,
        Status.STALE,
        Status.DONE,
        Status.FAILED,
        Status.UNKNOWN,
    }


@pytest.mark.parametrize("pair", FORBIDDEN, ids=_ids)
def test_t_sta_1_forbidden_in_python(pair: tuple[Status, Status]) -> None:
    with pytest.raises(IllegalTransitionError, match="transition interdite"):
        check_transition(*pair)


@pytest.mark.parametrize("pair", FORBIDDEN, ids=_ids)
def test_t_sta_1_forbidden_by_the_store(
    pair: tuple[Status, Status],
    reach,
    store: RequestStore,
    now: datetime.datetime,
) -> None:
    start, end = pair
    request = reach(start, 1)
    with pytest.raises(IllegalTransitionError):
        store.transition(request.id, start, end, now)
    assert store.get(request.id) == request


@pytest.mark.parametrize("pair", FORBIDDEN, ids=_ids)
def test_t_sta_1_forbidden_by_the_database(
    pair: tuple[Status, Status],
    reach,
    store: RequestStore,
    database: sqlite3.Connection,
) -> None:
    start, end = pair
    request = reach(start, 1)
    with pytest.raises(sqlite3.IntegrityError):
        database.execute(
            "UPDATE requests SET status = ? WHERE id = ?", (end, request.id)
        )
    assert store.get(request.id) == request


@pytest.mark.parametrize("pair", ALLOWED, ids=_ids)
def test_t_sta_1_allowed(
    pair: tuple[Status, Status],
    reach,
    store: RequestStore,
    approve_request,
    now: datetime.datetime,
) -> None:
    start, end = pair
    check_transition(start, end)
    request = reach(start, 1)
    if end is Status.PENDING:
        store.set_pending(request.id, {"n": 1}, now)
    elif end is Status.APPROVED:
        approve_request(request)
    elif end is Status.EXPIRED:
        store.transition(request.id, start, end, now + store._ttl)
    else:
        store.transition(request.id, start, end, now)
    after = store.get(request.id)
    assert after is not None
    assert after.status is end


def test_t_sta_1_database_lists_the_python_table(database: sqlite3.Connection) -> None:
    trigger = database.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'requests_transition'"
    ).fetchone()[0]
    listed = {pair for pair in PAIRS if f"('{pair[0]}', '{pair[1]}')" in trigger}
    assert listed == TRANSITIONS
