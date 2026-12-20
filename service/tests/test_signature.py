"""Canonical form and challenges: vectors of annex A (T-SIG-10), R-CAN, R-SIG-1."""

import json
import re
import uuid
from pathlib import Path

import pytest

from angel_service.signature.canonical import (
    CanonicalError,
    canonical_bytes,
    load_canonical,
    sha256,
)
from angel_service.signature.challenge import (
    approval_challenge,
    login_challenge,
    new_nonce,
)

SPECIFICATION = Path(__file__).parents[2] / "doc" / "specification-service.md"
PAYLOAD_SHA256 = "b41ecbd5c349cb57b95b82e2d7a1bf699d29e270dec5c0b30b8996d3d6b7d29f"
REQUEST_ID = uuid.UUID("018f3c1e7b2a7c4d9e5f0123456789ab")
NONCE = bytes(range(32))
APPROVAL = "1d2070da133987eb146c54139fb40fbed6c48ee23a06394cbd247ac827bfda1b"
LOGIN = "89ef462a1dbe6dbbbc1b9ee7edd5233dfb9ddec0e5eb1bec8e6e3d915df8af39"
SOURCES = [
    "dd470bedf3a00c801f812336e14d7ddcb899f558aa4a097f74726a8d7bb7cb3d",
    "d3b1bf887222a7ad537188a7f838cb121f0c36a1b9d388ba986dd3c9ff0f7e6a",
    "666a8ff5ae78b525db35cde387d781f8b97ece56ce393d8726bee1d444135617",
]


def _annex_blocks() -> list[str]:
    """The ```text blocks of annex A, read from the specification."""
    text = SPECIFICATION.read_text(encoding="utf-8")
    annex = text[text.index("## Annexe A") : text.index("## Annexe B")]
    return re.findall(r"```text\n(.*?)\n```", annex, re.DOTALL)


def test_t_sig_10_payload_is_canonical() -> None:
    """R-CAN-4: the vector of annex A, to the byte."""
    payload_line = _annex_blocks()[0].encode("utf-8")
    assert len(payload_line) == 1145
    assert canonical_bytes(json.loads(payload_line)) == payload_line
    assert sha256(payload_line).hex() == PAYLOAD_SHA256


def test_t_sig_10_source_fingerprints() -> None:
    lines = _annex_blocks()[1].splitlines()
    assert [sha256(canonical_bytes(json.loads(line))).hex() for line in lines] == (
        SOURCES
    )
    assert [canonical_bytes(json.loads(line)) for line in lines] == [
        line.encode("utf-8") for line in lines
    ]


def test_t_sig_10_approval_challenge() -> None:
    digest = bytes.fromhex(PAYLOAD_SHA256)
    assert approval_challenge(REQUEST_ID, digest, NONCE).hex() == APPROVAL


def test_t_sig_10_login_challenge() -> None:
    assert login_challenge(NONCE).hex() == LOGIN


def test_t_sig_3_login_and_approval_challenges_differ() -> None:
    digest = bytes.fromhex(PAYLOAD_SHA256)
    assert approval_challenge(REQUEST_ID, digest, NONCE) != login_challenge(NONCE)


@pytest.mark.parametrize(
    ("digest", "nonce"),
    [(bytes(31), NONCE), (bytes(32), NONCE[:31]), (bytes(33), NONCE)],
)
def test_r_sig_1_lengths_checked(digest: bytes, nonce: bytes) -> None:
    with pytest.raises(ValueError, match="32 octets"):
        approval_challenge(REQUEST_ID, digest, nonce)


def test_r_ses_1_nonce_length_checked() -> None:
    with pytest.raises(ValueError, match="32 octets"):
        login_challenge(bytes(16))


def test_r_sig_1_nonce_is_fresh() -> None:
    first, second = new_nonce(), new_nonce()
    assert len(first) == 32
    assert first != second


def test_r_can_1_format() -> None:
    value = {"b": [1, True, None], "a": {"z": "été", "y": -3}}
    expected = '{"a":{"y":-3,"z":"été"},"b":[1,true,null]}'.encode()
    assert canonical_bytes(value) == expected


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ({"a": 1.0}, r"\$\.a : type float refusé"),
        ({"a": [{"b": 0.5}]}, r"\$\.a\[0\]\.b : type float"),
        ({"a": 2**53}, "entier hors"),
        ({"a": -(2**53)}, "entier hors"),
        ({"é": 1}, "non ASCII"),
        ({1: 1}, "non ASCII"),
        ({"a": "\ud800"}, "non encodable"),
        ({"a": (1, 2)}, "type tuple"),
        ({"a": b"x"}, "type bytes"),
    ],
)
def test_r_can_2_refused(value: object, problem: str) -> None:
    with pytest.raises(CanonicalError, match=problem):
        canonical_bytes(value)


def test_r_can_2_bounds_accepted() -> None:
    assert (
        canonical_bytes([2**53 - 1, -(2**53 - 1)])
        == b"[9007199254740991,-9007199254740991]"
    )


def test_r_can_3_load_canonical() -> None:
    data = canonical_bytes({"a": "été"})
    assert load_canonical(data) == {"a": "été"}


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        (b'{"a": 1}', "non canoniques"),
        (b'{"b":1,"a":2}', "non canoniques"),
        (b'{"a":1,"a":2}', "non canoniques"),
        (b'{"a":"\\u00e9"}', "non canoniques"),
        (b'{"a":1.5}', "type float"),
        (b"\xff", "JSON illisible"),
        (b"{", "JSON illisible"),
    ],
)
def test_r_can_3_load_refuses(data: bytes, problem: str) -> None:
    with pytest.raises(CanonicalError, match=problem):
        load_canonical(data)
