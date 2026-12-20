"""Requests: deposit, duplicates, limit, frozen payload, conditioned transitions."""

import datetime
import json
import sqlite3
import uuid

import pytest

from angel_service.journal import Journal
from angel_service.signature.canonical import CanonicalError, canonical_bytes, sha256
from angel_service.state import IllegalTransitionError, Status
from angel_service.storage.database import open_database
from angel_service.storage.records import (
    DuplicatePendingError,
    Failure,
    NotPendingError,
    TooManyPendingError,
    found,
)
from angel_service.storage.requests import RequestStore


def _journal(stream) -> list[dict[str, object]]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_r_req_5_deposit_is_preparing(store, make_request, now, journal_stream) -> None:
    deposit = store.create(make_request(1), now)
    request = deposit.request
    assert not deposit.duplicate
    assert request.status is Status.PREPARING
    assert (request.kind, request.agent, request.task, request.reason) == (
        "run",
        "agent-a",
        "1",
        "essai",
    )
    assert request.payload is None
    assert request.payload_sha256 is None
    assert request.pending_at is None
    assert request.expires_at is None
    assert request.error is None
    assert request.created_at == request.updated_at == "2026-01-15T10:00:00Z"
    assert uuid.UUID(request.id).version == 7
    (line,) = _journal(journal_stream)
    assert (line["event"], line["request_id"], line["agent"]) == (
        "request.created",
        request.id,
        "agent-a",
    )


def test_r_req_5_creation_kept_in_events(store, make_request, now, database) -> None:
    request = store.create(make_request(1), now).request
    rows = database.execute("SELECT event, request_id, details FROM events").fetchall()
    assert rows == [
        ("request.created", request.id, b'{"kind":"run","task":"1"}'),
    ]


def test_r_req_3_same_deposit_while_preparing(store, make_request, now) -> None:
    first = store.create(make_request(1), now).request
    again = store.create(make_request(1, reason="autre raison"), now)
    assert again.duplicate
    assert again.request == first


def test_r_req_3_other_deposit_is_new(store, make_request, now) -> None:
    first = store.create(make_request(1), now).request
    assert store.create(make_request(2), now).request.id != first.id
    other_agent = store.create(make_request(1, agent="agent-b"), now)
    assert not other_agent.duplicate


def test_r_req_3_same_deposit_after_preparation(store, make_request, now) -> None:
    first = store.create(make_request(1), now).request
    store.transition(first.id, Status.PREPARING, Status.REFUSED, now, Failure("x"))
    again = store.create(make_request(1), now)
    assert not again.duplicate
    assert again.request.id != first.id


def test_r_req_4_too_many_pending(store, make_request, now, journal_stream) -> None:
    store.create(make_request(1), now)
    pending = store.create(make_request(2), now).request
    store.set_pending(pending.id, {"n": 2}, now)
    store.create(make_request(3), now)
    fourth = make_request(4)
    with pytest.raises(TooManyPendingError) as error:
        store.create(fourth, now)
    assert error.value.code == "too_many_pending"
    last = _journal(journal_stream)[-1]
    assert (last["event"], last["level"], last["details"]) == (
        "request.refused",
        "warning",
        {"code": "too_many_pending"},
    )
    assert store.create(make_request(4, agent="agent-b"), now).request


def test_r_req_4_closed_requests_do_not_count(store, make_request, now) -> None:
    for number in range(1, 4):
        request = store.create(make_request(number), now).request
        store.transition(request.id, Status.PREPARING, Status.CANCELLED, now)
    assert store.create(make_request(4), now).request


def test_r_req_4_duplicate_still_answered_at_the_limit(
    store, make_request, now
) -> None:
    for number in range(1, 4):
        store.create(make_request(number), now)
    assert store.create(make_request(1), now).duplicate


def test_r_req_7_set_pending(store, make_request, now, ttl) -> None:
    request = store.create(make_request(1), now).request
    payload = {"kind": "run", "motd": "été"}
    later = now + datetime.timedelta(seconds=40)
    pending = store.set_pending(request.id, payload, later)
    assert pending.status is Status.PENDING
    assert pending.payload == canonical_bytes(payload)
    assert pending.payload_sha256 == sha256(canonical_bytes(payload))
    assert pending.pending_at == "2026-01-15T10:00:40Z"
    assert pending.expires_at == "2026-01-15T10:30:40Z"
    assert pending.created_at == "2026-01-15T10:00:00Z"
    assert later + ttl == datetime.datetime(
        2026, 1, 15, 10, 30, 40, tzinfo=datetime.UTC
    )


def test_r_req_2_set_pending_once(store, make_request, now) -> None:
    request = store.create(make_request(1), now).request
    pending = store.set_pending(request.id, {"n": 1}, now)
    with pytest.raises(NotPendingError):
        store.set_pending(request.id, {"n": 2}, now)
    assert store.get(request.id) == pending


def test_r_can_2_payload_without_canonical_form(store, make_request, now) -> None:
    request = store.create(make_request(1), now).request
    with pytest.raises(CanonicalError):
        store.set_pending(request.id, {"n": 1.5}, now)
    assert store.get(request.id) == request


def test_r_req_3_same_payload_already_pending(store, make_request, now) -> None:
    first = store.create(make_request(1), now).request
    store.set_pending(first.id, {"n": 1}, now)
    second = store.create(make_request(2), now).request
    with pytest.raises(DuplicatePendingError) as error:
        store.set_pending(second.id, {"n": 1}, now)
    assert error.value.existing == first.id
    assert store.get(second.id) == second
    other = store.create(make_request(3, agent="agent-b"), now).request
    assert store.set_pending(other.id, {"n": 1}, now).status is Status.PENDING


def test_r_sta_2_transition_from_another_state(store, reach, now) -> None:
    request = reach(Status.PENDING, 1)
    store.transition(request.id, Status.PENDING, Status.REJECTED, now)
    with pytest.raises(NotPendingError):
        store.transition(request.id, Status.PENDING, Status.CANCELLED, now)
    after = store.get(request.id)
    assert after is not None
    assert after.status is Status.REJECTED


def test_r_sta_2_two_connections(store, reach, now, state_dir, journal_stream) -> None:
    """The second writer finds the state changed and does nothing."""
    request = reach(Status.PENDING, 1)
    other = open_database(state_dir)
    try:
        second = RequestStore(
            other,
            Journal(journal_stream),
            request_ttl=datetime.timedelta(seconds=60),
            max_pending=3,
        )
        second.transition(request.id, Status.PENDING, Status.CANCELLED, now)
        with pytest.raises(NotPendingError):
            store.transition(request.id, Status.PENDING, Status.REJECTED, now)
    finally:
        other.close()


def test_r_sta_2_unknown_request(store, now) -> None:
    with pytest.raises(NotPendingError):
        store.transition("absente", Status.PENDING, Status.REJECTED, now)
    assert store.get("absente") is None


def test_r_sta_3_no_change_once_expired(store, reach, now, ttl) -> None:
    request = reach(Status.PENDING, 1)
    with pytest.raises(NotPendingError):
        store.transition(request.id, Status.PENDING, Status.REJECTED, now + ttl)
    with pytest.raises(NotPendingError):
        store.transition(request.id, Status.PENDING, Status.EXPIRED, now)
    with pytest.raises(sqlite3.IntegrityError, match="approbation absente"):
        store._db.execute(
            "UPDATE requests SET status = 'approved' WHERE id = ?", (request.id,)
        )


def test_r_sta_3_expire_due(store, reach, now, ttl) -> None:
    due = reach(Status.PENDING, 1)
    store._ttl = ttl * 2
    later = reach(Status.PENDING, 2)
    preparing = reach(Status.PREPARING, 3)
    assert store.expire_due(now + ttl) == [due.id]
    assert store.expire_due(now + ttl) == []
    statuses = [store.get(r.id).status for r in (due, later, preparing)]
    assert statuses == [Status.EXPIRED, Status.PENDING, Status.PREPARING]


@pytest.mark.parametrize("end", [Status.PENDING, Status.APPROVED])
def test_r_sta_2_own_operations(store, reach, now, end) -> None:
    start = Status.PREPARING if end is Status.PENDING else Status.PENDING
    request = reach(start, 1)
    with pytest.raises(IllegalTransitionError, match="propre opération"):
        store.transition(request.id, start, end, now)


def test_r_req_6_failure_is_kept(store, reach, now, journal_stream) -> None:
    request = reach(Status.PREPARING, 1)
    failure = Failure("prepare_timeout", {"seconds": 900})
    refused = store.transition(
        request.id, Status.PREPARING, Status.REFUSED, now, failure
    )
    assert refused.error == failure
    last = _journal(journal_stream)[-1]
    assert (last["event"], last["details"]) == (
        "request.state_changed",
        {"from": "preparing", "to": "refused", "code": "prepare_timeout"},
    )


def test_failure_details_not_an_object(store, reach, now, database) -> None:
    request = reach(Status.PREPARING, 1)
    store.transition(request.id, Status.PREPARING, Status.REFUSED, now, Failure("x"))
    database.execute(
        "UPDATE requests SET error_details = x'5b5d' WHERE id = ?", (request.id,)
    )
    assert store.get(request.id).error == Failure("x", {})


def test_found_refuses_none() -> None:
    with pytest.raises(LookupError):
        found(None)
