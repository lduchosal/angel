"""Login and sessions (R-SES-1, R-SES-3, R-SES-7, T-SIG-3)."""

import dataclasses
import datetime
import json

import pytest
from service_support import Authenticator, with_keys

from angel_service.config import load_config
from angel_service.human.approval import Approvals
from angel_service.human.keys import Keys
from angel_service.human.login import Logins
from angel_service.journal import Journal
from angel_service.signature.assertion import SignatureInvalidError, b64url_decode
from angel_service.state import Status
from angel_service.storage import challenges
from angel_service.storage.database import transaction
from angel_service.storage.sessions import (
    close_session,
    find_session,
    token_sha256,
)

ALICE = Authenticator()
ADDRESS = "192.0.2.10"


@pytest.fixture
def config(data, write):
    return load_config(write(with_keys(data, {"alice": [ALICE]})))


@pytest.fixture
def logins(database, journal_stream, config):
    return Logins(
        database, Journal(journal_stream), config.approval, Keys(config.users)
    )


def _login(logins, now, address=ADDRESS, key=ALICE):
    options = logins.options(address, now)
    return logins.login(address, key.sign(b64url_decode(options["challenge"])), now)


def test_r_ses_1_login_opens_a_session(logins, database, now, journal_stream) -> None:
    options = logins.options(ADDRESS, now)
    assert options["allowCredentials"] == [
        {"type": "public-key", "id": ALICE.credential_b64}
    ]
    assert options["userVerification"] == "required"
    result = logins.login(ADDRESS, ALICE.sign(b64url_decode(options["challenge"])), now)
    assert result.user == "alice"
    session = find_session(database, result.token, now)
    assert session.user == "alice"
    stored = database.execute("SELECT token_sha256 FROM sessions").fetchall()
    assert stored == [(token_sha256(result.token),)]
    assert result.token.encode() not in b"".join(row[0] for row in stored)
    last = json.loads(journal_stream.getvalue().splitlines()[-1])
    assert (last["event"], last["user"]) == ("login.succeeded", "alice")


def test_r_ses_3_session_expires_and_closes(logins, database, now) -> None:
    result = _login(logins, now)
    later = now + datetime.timedelta(seconds=28800)
    assert find_session(database, result.token, later) is None
    session = find_session(database, result.token, now)
    close_session(database, session)
    assert find_session(database, result.token, now) is None


@pytest.mark.parametrize("token", ["", "abc", "A" * 43 + "=", "x" * 100])
def test_r_ses_3_malformed_cookie(database, now, token) -> None:
    assert find_session(database, token, now) is None


def test_r_ses_1_challenge_used_once(logins, now) -> None:
    options = logins.options(ADDRESS, now)
    assertion = ALICE.sign(b64url_decode(options["challenge"]))
    logins.login(ADDRESS, assertion, now)
    with pytest.raises(SignatureInvalidError, match="inconnu ou déjà utilisé"):
        logins.login(ADDRESS, assertion, now)


def test_r_ses_7_challenge_bound_to_the_address(logins, now) -> None:
    options = logins.options(ADDRESS, now)
    assertion = ALICE.sign(b64url_decode(options["challenge"]))
    with pytest.raises(SignatureInvalidError, match="inconnu"):
        logins.login("192.0.2.99", assertion, now)


def test_r_ses_7_twenty_challenges_per_address(logins, database, now) -> None:
    first = logins.options(ADDRESS, now)
    for _ in range(20):
        logins.options(ADDRESS, now)
    logins.options("192.0.2.99", now)
    counts = dict(
        database.execute(
            "SELECT client_address, count(*) FROM challenges GROUP BY client_address"
        ).fetchall()
    )
    assert counts == {ADDRESS: 20, "192.0.2.99": 1}
    replayed = ALICE.sign(b64url_decode(first["challenge"]))
    with pytest.raises(SignatureInvalidError, match="inconnu"):
        logins.login(ADDRESS, replayed, now)


def test_login_challenge_expired(logins, now, journal_stream) -> None:
    options = logins.options(ADDRESS, now)
    assertion = ALICE.sign(b64url_decode(options["challenge"]))
    later = now + datetime.timedelta(seconds=120)
    with pytest.raises(SignatureInvalidError, match="expiré"):
        logins.login(ADDRESS, assertion, later)
    last = json.loads(journal_stream.getvalue().splitlines()[-1])
    assert (last["event"], last["details"]["client_address"]) == (
        "login.failed",
        ADDRESS,
    )


def test_login_unknown_key(logins, now) -> None:
    with pytest.raises(SignatureInvalidError, match="clé non configurée"):
        _login(logins, now, key=Authenticator())


def test_login_unreadable_client_data(logins, now) -> None:
    options = logins.options(ADDRESS, now)
    assertion = ALICE.sign(b64url_decode(options["challenge"]))
    with pytest.raises(SignatureInvalidError, match="inconnu"):
        logins.login(
            ADDRESS, dataclasses.replace(assertion, client_data_json=b"{"), now
        )


def test_login_purges_expired(logins, database, now) -> None:
    logins.options(ADDRESS, now)
    _login(logins, now)
    later = now + datetime.timedelta(days=2)
    logins.options(ADDRESS, later)
    assert database.execute("SELECT count(*) FROM challenges").fetchone() == (1,)
    assert database.execute("SELECT count(*) FROM sessions").fetchone() == (0,)


def test_t_sig_3_login_signature_as_approval(fx) -> None:
    logins, database, journal_stream, config, reach, now, store = (
        fx.logins,
        fx.database,
        fx.journal_stream,
        fx.config,
        fx.reach,
        fx.now,
        fx.store,
    )
    approvals = Approvals(
        database, Journal(journal_stream), config.approval, Keys(config.users)
    )
    request = reach(Status.PENDING, 1)
    result = _login(logins, now)
    session = find_session(database, result.token, now)
    approvals.challenge(request.id, session, request.payload_sha256, now)
    options = logins.options(ADDRESS, now)
    login_assertion = ALICE.sign(b64url_decode(options["challenge"]))
    with pytest.raises(SignatureInvalidError):
        approvals.approve(request.id, session, login_assertion, now)
    assert store.get(request.id).status is Status.PENDING


def test_purge_keeps_valid(database, now) -> None:
    with transaction(database):
        challenges.add_login(database, b"a" * 32, bytes(32), ADDRESS, now)
        challenges.add_login(
            database, b"b" * 32, bytes(32), ADDRESS, now + datetime.timedelta(seconds=1)
        )
        challenges.purge(database, now)
    assert database.execute("SELECT challenge FROM challenges").fetchall() == [
        (b"b" * 32,)
    ]
