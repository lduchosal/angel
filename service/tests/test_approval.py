"""Signature of a request by a human (T-SIG-1, 2, 6, 8, 9; R-SIG-2, 3, 6, 7)."""

import dataclasses
import datetime
import json
import threading
import uuid

import pytest
from service_support import Authenticator, with_keys

from angel_service.config import load_config
from angel_service.human.approval import Approvals
from angel_service.human.keys import Keys
from angel_service.journal import Journal
from angel_service.signature.assertion import (
    SignatureInvalidError,
    b64url_decode,
    b64url_encode,
)
from angel_service.state import Status
from angel_service.storage.database import open_database, transaction
from angel_service.storage.records import (
    NotFoundError,
    NotPendingError,
    PayloadMismatchError,
)
from angel_service.storage.sessions import find_session, open_session

ALICE, BOB = Authenticator(), Authenticator(algorithm=-8)


@pytest.fixture
def config(data, write):
    return load_config(write(with_keys(data, {"alice": [ALICE], "bob": [BOB]})))


@pytest.fixture
def approvals(database, journal_stream, config):
    return Approvals(
        database, Journal(journal_stream), config.approval, Keys(config.users)
    )


@pytest.fixture
def session(database, now):
    def make(user="alice"):
        with transaction(database):
            token = open_session(database, user, now, datetime.timedelta(hours=1))
        return find_session(database, token, now)

    return make


def _sign(approvals, request, session, now, key=ALICE, **changes):
    options = approvals.challenge(request.id, session, request.payload_sha256, now)
    return key.sign(b64url_decode(options["challenge"]), **changes)


def _status(store, request):
    return store.get(request.id).status


def test_r_sig_4_options(approvals, reach, session, now) -> None:
    request = reach(Status.PENDING, 1)
    options = approvals.challenge(request.id, session(), request.payload_sha256, now)
    assert options["rpId"] == "approve.example.org"
    assert options["userVerification"] == "required"
    assert options["timeout"] == 120_000
    assert options["allowCredentials"] == [
        {"type": "public-key", "id": ALICE.credential_b64}
    ]
    assert len(b64url_decode(options["challenge"])) == 32


def test_r_sig_5_approved(fx) -> None:
    """R-SIG-7: the proof is kept, to be checked again later."""
    approvals, reach, session, now, store, database, journal_stream = (
        fx.approvals,
        fx.reach,
        fx.session,
        fx.now,
        fx.store,
        fx.database,
        fx.journal_stream,
    )
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now)
    approvals.approve(request.id, alice, assertion, now)
    assert _status(store, request) is Status.APPROVED
    stored = store.get(request.id)
    assert (stored.decided_by, stored.decision_comment) == ("alice", None)
    row = database.execute(
        "SELECT user, credential_id, public_key, authenticator_data,"
        " client_data_json, signature, length(nonce), payload_sha256"
        " FROM approvals WHERE request_id = ?",
        (request.id,),
    ).fetchone()
    assert row == (
        "alice",
        ALICE.credential_b64,
        ALICE.public_key(),
        assertion.authenticator_data,
        assertion.client_data_json,
        assertion.signature,
        32,
        request.payload_sha256,
    )
    counter = database.execute("SELECT sign_count FROM credential_counters").fetchone()
    assert counter == (ALICE.counter,)
    assert database.execute("SELECT count(*) FROM challenges").fetchone() == (0,)
    events = [
        json.loads(line)["event"] for line in journal_stream.getvalue().splitlines()
    ]
    assert events[-2:] == ["approval.verified", "request.state_changed"]


def test_t_sig_1_signature_sent_twice(approvals, reach, session, now, store) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now)
    approvals.approve(request.id, alice, assertion, now)
    with pytest.raises(SignatureInvalidError, match="challenge inconnu"):
        approvals.approve(request.id, alice, assertion, now)
    assert _status(store, request) is Status.APPROVED


def test_t_sig_2_signature_of_a_for_b(approvals, reach, session, now, store) -> None:
    first, second = reach(Status.PENDING, 1), reach(Status.PENDING, 2)
    alice = session()
    assertion = _sign(approvals, first, alice, now)
    with pytest.raises(SignatureInvalidError):
        approvals.approve(second.id, alice, assertion, now)
    assert _status(store, second) is Status.PENDING
    # The challenge of the first request is still there: the attempt was on B.
    approvals.approve(first.id, alice, assertion, now)


def test_r_sig_2_challenge_consumed_by_a_failed_attempt(
    approvals, reach, session, now, store
) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    good = _sign(approvals, request, alice, now)
    bad = ALICE.sign(b64url_decode(b64url_encode(bytes(32))))
    with pytest.raises(SignatureInvalidError):
        approvals.approve(request.id, alice, bad, now)
    with pytest.raises(SignatureInvalidError, match="challenge inconnu"):
        approvals.approve(request.id, alice, good, now)
    assert _status(store, request) is Status.PENDING


def test_r_sig_2_challenge_of_another_session(approvals, reach, session, now) -> None:
    request = reach(Status.PENDING, 1)
    assertion = _sign(approvals, request, session(), now)
    other = session()
    with pytest.raises(SignatureInvalidError, match="challenge inconnu"):
        approvals.approve(request.id, other, assertion, now)


def test_t_sig_6_key_of_another_user(approvals, reach, session, now) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now, key=BOB)
    with pytest.raises(SignatureInvalidError, match="clé non configurée"):
        approvals.approve(request.id, alice, assertion, now)


def test_t_sig_6_unknown_key(approvals, reach, session, now) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now, key=Authenticator())
    with pytest.raises(SignatureInvalidError, match="clé non configurée"):
        approvals.approve(request.id, alice, assertion, now)


def test_t_sig_6_key_removed_from_configuration(fx) -> None:
    database, journal_stream, data, write, reach, session, now = (
        fx.database,
        fx.journal_stream,
        fx.data,
        fx.write,
        fx.reach,
        fx.session,
        fx.now,
    )
    config = load_config(write(with_keys(data, {"alice": [Authenticator()]})))
    approvals = Approvals(
        database, Journal(journal_stream), config.approval, Keys(config.users)
    )
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now, key=ALICE)
    with pytest.raises(SignatureInvalidError, match="clé non configurée"):
        approvals.approve(request.id, alice, assertion, now)


def test_t_sig_7_counter_not_increased(approvals, reach, session, now, store) -> None:
    first, second = reach(Status.PENDING, 1), reach(Status.PENDING, 2)
    alice = session()
    approvals.approve(first.id, alice, _sign(approvals, first, alice, now), now)
    replayed = _sign(approvals, second, alice, now, counter=ALICE.counter)
    with pytest.raises(SignatureInvalidError, match="sign count"):
        approvals.approve(second.id, alice, replayed, now)
    assert _status(store, second) is Status.PENDING


def test_t_sig_8_challenge_expired(approvals, reach, session, now, store) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now)
    later = now + datetime.timedelta(seconds=120)
    with pytest.raises(SignatureInvalidError, match="challenge expiré"):
        approvals.approve(request.id, alice, assertion, later)
    assert _status(store, request) is Status.PENDING


def test_t_sig_8_request_expired_between(fx) -> None:
    approvals, reach, session, now, store, ttl = (
        fx.approvals,
        fx.reach,
        fx.session,
        fx.now,
        fx.store,
        fx.ttl,
    )
    request = reach(Status.PENDING, 1)
    alice = session()
    start = now + ttl - datetime.timedelta(seconds=10)
    assertion = _sign(approvals, request, alice, start)
    with pytest.raises(NotPendingError):
        approvals.approve(request.id, alice, assertion, now + ttl)
    assert _status(store, request) is Status.PENDING
    with pytest.raises(SignatureInvalidError, match="challenge inconnu"):
        approvals.approve(request.id, alice, assertion, start)


def test_t_sig_9_two_simultaneous_approvals(fx) -> None:
    """R-SIG-6: one transaction: only one of two approvals goes through.

    Two sessions, two valid challenges: the database lets one through.
    """
    state_dir, config, approvals, reach, session, now, store, journal_stream = (
        fx.state_dir,
        fx.config,
        fx.approvals,
        fx.reach,
        fx.session,
        fx.now,
        fx.store,
        fx.journal_stream,
    )
    request = reach(Status.PENDING, 1)
    sessions = [session(), session()]
    assertions = [_sign(approvals, request, s, now) for s in sessions]
    results: list[str] = []
    barrier = threading.Barrier(2)

    def approve(alice, assertion) -> None:
        connection = open_database(state_dir)
        service = Approvals(
            connection, Journal(journal_stream), config.approval, Keys(config.users)
        )
        barrier.wait()
        try:
            service.approve(request.id, alice, assertion, now)
            results.append("approved")
        except NotPendingError:
            results.append("refused")
        finally:
            connection.close()

    threads = [
        threading.Thread(target=approve, args=pair)
        for pair in zip(sessions, assertions, strict=True)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["approved", "refused"]
    assert _status(store, request) is Status.APPROVED


def test_r_sig_3_payload_shown_differs(approvals, reach, session, now) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    with pytest.raises(PayloadMismatchError):
        approvals.challenge(request.id, alice, bytes(32), now)


@pytest.mark.parametrize("status", [Status.PREPARING, Status.REJECTED, Status.APPROVED])
def test_r_sig_2_challenge_only_while_pending(
    approvals, reach, session, now, status
) -> None:
    request = reach(status, 1)
    alice = session()
    with pytest.raises(NotPendingError):
        approvals.challenge(request.id, alice, bytes(32), now)


def test_challenge_unknown_request(approvals, session, now) -> None:
    unknown, alice = str(uuid.uuid4()), session()
    with pytest.raises(NotFoundError):
        approvals.challenge(unknown, alice, bytes(32), now)


def test_r_sig_5_unreadable_client_data_consumes(
    approvals, reach, session, now
) -> None:
    request = reach(Status.PENDING, 1)
    alice = session()
    good = _sign(approvals, request, alice, now)
    broken = dataclasses.replace(good, client_data_json=b"{")
    with pytest.raises(SignatureInvalidError, match="challenge inconnu"):
        approvals.approve(request.id, alice, broken, now)
    with pytest.raises(SignatureInvalidError, match="challenge inconnu"):
        approvals.approve(request.id, alice, good, now)


def test_r_ses_2_reject(fx) -> None:
    approvals, reach, session, now, store, database, journal_stream = (
        fx.approvals,
        fx.reach,
        fx.session,
        fx.now,
        fx.store,
        fx.database,
        fx.journal_stream,
    )
    request = reach(Status.PENDING, 1)
    approvals.reject(request.id, session("bob"), "pas maintenant", now)
    assert _status(store, request) is Status.REJECTED
    stored = store.get(request.id)
    assert (stored.decided_by, stored.decision_comment) == ("bob", "pas maintenant")
    (details,) = database.execute(
        "SELECT details FROM events WHERE request_id = ? ORDER BY id DESC LIMIT 1",
        (request.id,),
    ).fetchone()
    assert json.loads(details) == {
        "from": "pending",
        "to": "rejected",
        "by": "bob",
        "comment": "pas maintenant",
    }
    last = json.loads(journal_stream.getvalue().splitlines()[-1])
    assert (last["user"], last["details"]["by"]) == ("bob", "bob")


def test_r_ses_2_reject_without_comment_and_twice(fx) -> None:
    approvals, reach, session, now, store = (
        fx.approvals,
        fx.reach,
        fx.session,
        fx.now,
        fx.store,
    )
    request = reach(Status.PENDING, 1)
    approvals.reject(request.id, session(), "", now)
    stored = store.get(request.id)
    assert (stored.decided_by, stored.decision_comment) == ("alice", None)
    alice = session()
    with pytest.raises(NotPendingError):
        approvals.reject(request.id, alice, None, now)


def test_r_sta_3_reject_after_expiry(approvals, reach, session, now, ttl) -> None:
    request = reach(Status.PENDING, 1)
    alice, later = session(), now + ttl
    with pytest.raises(NotPendingError):
        approvals.reject(request.id, alice, None, later)


def test_r_sig_5_12_challenge_of_another_payload(
    approvals, reach, session, now, database
) -> None:
    """Defence in depth: a stored challenge that no longer matches the payload."""
    request = reach(Status.PENDING, 1)
    alice = session()
    assertion = _sign(approvals, request, alice, now)
    database.execute("UPDATE challenges SET nonce = ?", (bytes(32),))
    with pytest.raises(SignatureInvalidError, match="autre payload"):
        approvals.approve(request.id, alice, assertion, now)
