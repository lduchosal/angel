"""Check of an assertion, points 3 to 11 of R-SIG-5 (T-SIG-3 to T-SIG-7)."""

import dataclasses
import uuid

import cbor2
import pytest
from service_support import FLAG_BE, FLAG_UP, FLAG_UV, Authenticator

from angel_service.signature.assertion import (
    Expected,
    SignatureInvalidError,
    b64url_decode,
    b64url_encode,
    client_challenge,
    verify_assertion,
)
from angel_service.signature.challenge import approval_challenge, login_challenge

CHALLENGE = bytes(range(32))
_UUID = uuid.UUID("018f3c1e7b2a7c4d9e5f0123456789ab")
EXPECTED = Expected(
    challenge=CHALLENGE,
    origin="https://approve.example.org",
    rp_id="approve.example.org",
)


@pytest.fixture(params=[-7, -8], ids=["es256", "eddsa"])
def key(request) -> Authenticator:
    return Authenticator(algorithm=request.param)


def _refused(key: Authenticator, assertion, reason: str, stored: int = 0) -> None:
    public_key = key.public_key()
    with pytest.raises(SignatureInvalidError, match=reason):
        verify_assertion(assertion, EXPECTED, public_key, stored)


def test_r_sig_5_valid(key: Authenticator) -> None:
    assert verify_assertion(key.sign(CHALLENGE), EXPECTED, key.public_key(), 0) == 1
    assert verify_assertion(key.sign(CHALLENGE), EXPECTED, key.public_key(), 1) == 2


def test_r_sig_5_counter_zero_on_both_sides(key: Authenticator) -> None:
    assertion = key.sign(CHALLENGE, counter=0)
    assert verify_assertion(assertion, EXPECTED, key.public_key(), 0) == 0


def test_r_sig_5_backup_flag_accepted(key: Authenticator) -> None:
    assertion = key.sign(CHALLENGE, flags=FLAG_UP | FLAG_UV | FLAG_BE)
    assert verify_assertion(assertion, EXPECTED, key.public_key(), 0) == 1


def test_r_sig_5_3_type(key: Authenticator) -> None:
    _refused(key, key.sign(CHALLENGE, client={"type": "webauthn.create"}), "type")


def test_r_sig_5_4_challenge(key: Authenticator) -> None:
    _refused(key, key.sign(bytes(32)), "challenge différent")


def test_t_sig_3_login_signature_as_approval(key: Authenticator) -> None:
    nonce = bytes(32)
    expected = dataclasses.replace(
        EXPECTED, challenge=approval_challenge(_UUID, bytes(32), nonce)
    )
    assertion = key.sign(login_challenge(nonce))
    public_key = key.public_key()
    with pytest.raises(SignatureInvalidError, match="challenge différent"):
        verify_assertion(assertion, expected, public_key, 0)


@pytest.mark.parametrize(
    ("client", "reason"),
    [
        ({"origin": "https://evil.example.org"}, "origine différente"),
        ({"origin": "https://approve.example.org:443"}, "origine différente"),
        ({"origin": "http://approve.example.org"}, "origine différente"),
        ({"crossOrigin": True}, "crossOrigin présent"),
        ({"crossOrigin": "false"}, "crossOrigin présent"),
        ({"topOrigin": "https://approve.example.org"}, "topOrigin présent"),
    ],
    ids=["other", "port", "http", "cross-origin", "cross-origin-text", "top-origin"],
)
def test_t_sig_4_origin(key: Authenticator, client, reason) -> None:
    _refused(key, key.sign(CHALLENGE, client=client), reason)


def test_t_sig_4_cross_origin_absent_accepted(key: Authenticator) -> None:
    """R-SIG-8: crossOrigin checked by our code."""
    assertion = key.sign(CHALLENGE, client={"crossOrigin": None})
    assert b"crossOrigin" not in assertion.client_data_json
    assert verify_assertion(assertion, EXPECTED, key.public_key(), 0) == 1


def test_r_sig_5_7_rp_id(key: Authenticator) -> None:
    _refused(key, key.sign(CHALLENGE, rp_id="example.org"), "rpIdHash différent")


@pytest.mark.parametrize(
    ("flags", "reason"),
    [(FLAG_UP, "UV"), (FLAG_UV, "UP"), (0, "UP")],
    ids=["uv-0", "up-0", "none"],
)
def test_t_sig_5_flags(key: Authenticator, flags, reason) -> None:
    _refused(key, key.sign(CHALLENGE, flags=flags), reason)


@pytest.mark.parametrize("counter", [5, 4, 0], ids=["equal", "lower", "zero"])
def test_t_sig_7_counter(key: Authenticator, counter) -> None:
    _refused(key, key.sign(CHALLENGE, counter=counter), "webauthn", stored=5)


def test_r_sig_5_10_signature(key: Authenticator) -> None:
    assertion = key.sign(CHALLENGE)
    forged = dataclasses.replace(assertion, signature=key.sign(bytes(32)).signature)
    _refused(key, forged, "webauthn")


def test_r_sig_5_10_other_key(key: Authenticator) -> None:
    other = Authenticator(algorithm=key.algorithm)
    assertion, public_key = key.sign(CHALLENGE), other.public_key()
    with pytest.raises(SignatureInvalidError, match="webauthn"):
        verify_assertion(assertion, EXPECTED, public_key, 0)


@pytest.mark.parametrize(
    "cose",
    [
        {1: 2, 3: -35, -1: 2, -2: bytes(48), -3: bytes(48)},
        {1: 2, 3: -7, -1: 2, -2: bytes(48), -3: bytes(48)},
        {1: 3, 3: -257, -1: bytes(256), -2: b"\x01\x00\x01"},
        {1: 1, 3: -8, -1: 7, -2: bytes(57)},
        {1: 1, 3: -7, -1: 1, -2: bytes(32), -3: bytes(32)},
    ],
    ids=["es384", "es256-on-p384", "rs256", "ed448", "es256-as-okp"],
)
def test_r_sig_5_9_algorithm(key: Authenticator, cose) -> None:
    """R-SIG-8: the algorithm checked by our code."""
    assertion, public_key = key.sign(CHALLENGE), cbor2.dumps(cose)
    with pytest.raises(SignatureInvalidError, match="algorithme"):
        verify_assertion(assertion, EXPECTED, public_key, 0)


@pytest.mark.parametrize(
    "public_key",
    [
        b"\xa0",
        b"\xff\xff",
        b"\xa1\x01",
        b"\xa1\x01\x02",
        b"\x80",
        b"\x04" + bytes(64),
        cbor2.dumps({1: 2, 3: -7, -1: 1, -2: bytes(31), -3: bytes(32)}),
        cbor2.dumps({1: 2, 3: -7, -1: 1, -2: bytes(32)}),
        cbor2.dumps({1: 1, 3: -8, -1: 6, -2: "x" * 32}),
        b"\xa2\x01\x01\x01\x02",  # the same label twice
    ],
)
def test_r_sig_5_9_malformed_key(key: Authenticator, public_key) -> None:
    assertion = key.sign(CHALLENGE)
    with pytest.raises(SignatureInvalidError, match="clé publique illisible"):
        verify_assertion(assertion, EXPECTED, public_key, 0)


def test_authenticator_data_too_short(key: Authenticator) -> None:
    assertion = dataclasses.replace(key.sign(CHALLENGE), authenticator_data=bytes(36))
    _refused(key, assertion, "trop court")


@pytest.mark.parametrize(
    ("client_data", "reason"),
    [
        (b"\xff", "illisible"),
        (b"{", "illisible"),
        (b"[]", "pas un objet"),
        (b'{"type": "webauthn.get"}', "sans challenge"),
        (b'{"type": "webauthn.get", "challenge": "a+b"}', "base64url"),
    ],
)
def test_client_data_malformed(key: Authenticator, client_data, reason) -> None:
    assertion = dataclasses.replace(key.sign(CHALLENGE), client_data_json=client_data)
    _refused(key, assertion, reason)


def test_client_challenge(key: Authenticator) -> None:
    assert client_challenge(key.sign(CHALLENGE).client_data_json) == CHALLENGE


@pytest.mark.parametrize("value", ["AQIDBA=", "AQIDBB", "A", "a b"])
def test_b64url_refused(value: str) -> None:
    with pytest.raises(SignatureInvalidError, match="base64url"):
        b64url_decode(value)


def test_b64url_round_trip() -> None:
    assert b64url_decode(b64url_encode(b"\xfb\xff")) == b"\xfb\xff"
    assert b64url_encode(b"\xfb\xff") == "-_8"
