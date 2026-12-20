"""Check of a WebAuthn assertion, points 3 to 11 of R-SIG-5.

Points 3 to 6 and 9 are checked here, by reading clientDataJSON and the public key
directly (R-SIG-8): ``webauthn`` 3.x compares the challenge without constant time, reads
crossOrigin without checking it, ignores topOrigin and accepts other algorithms.
``webauthn`` then checks the rpIdHash, the UP and UV flags, the signature and the
counter (7, 8, 10, 11), which are also checked here for the flags.
"""

import base64
import dataclasses
import hashlib
import hmac
import json

from webauthn import verify_authentication_response
from webauthn.helpers import parse_cbor
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticationCredential,
    AuthenticatorAssertionResponse,
)

_FLAG_UP = 0x01
_FLAG_UV = 0x04
_FLAGS_OFFSET = 32
_MIN_AUTHENTICATOR_DATA = 37
# COSE labels (RFC 9053): key type, algorithm, curve, coordinates.
_KTY, _ALG, _CRV, _X, _Y = 1, 3, -1, -2, -3
_ES256 = (2, -7, 1)  # EC2, ES256, P-256
_EDDSA = (1, -8, 6)  # OKP, EdDSA, Ed25519
_COORDINATE = 32
_COORDINATES: dict[tuple[object, object, object], tuple[int, ...]] = {
    _EDDSA: (_X,),
    _ES256: (_X, _Y),
}


class SignatureInvalidError(Exception):
    """The assertion does not prove the approval: the reason is for the journal."""


@dataclasses.dataclass(frozen=True)
class Assertion:
    """What navigator.credentials.get() returned, decoded from base64url."""

    credential_id: str
    client_data_json: bytes
    authenticator_data: bytes
    signature: bytes


@dataclasses.dataclass(frozen=True)
class Expected:
    """What the assertion must carry: our challenge, origin and rp_id."""

    challenge: bytes
    origin: str
    rp_id: str


def b64url_decode(value: str) -> bytes:
    """Decode base64url without padding, refusing any other form.

    Args:
        value: the text.

    Returns:
        The bytes.

    Raises:
        SignatureInvalidError: not canonical base64url.
    """
    try:
        data = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except ValueError:  # binascii.Error included
        message = "base64url invalide"
        raise SignatureInvalidError(message) from None
    if b64url_encode(data) != value:
        message = "base64url non canonique"
        raise SignatureInvalidError(message)
    return data


def b64url_encode(data: bytes) -> str:
    """Encode bytes as base64url without padding.

    Args:
        data: the bytes.

    Returns:
        The text.
    """
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def verify_assertion(
    assertion: Assertion, expected: Expected, public_key: bytes, stored_count: int
) -> int:
    """Check points 3 to 11 of R-SIG-5.

    Args:
        assertion: the response of the authenticator.
        expected: our challenge, origin and rp_id.
        public_key: the COSE key of the credential, from the configuration.
        stored_count: the last counter seen for this credential.

    Returns:
        The new counter.

    Raises:
        SignatureInvalidError: any check fails.
    """
    _check_client_data(assertion.client_data_json, expected)
    _check_flags(assertion.authenticator_data, expected.rp_id)
    _check_algorithm(public_key)
    credential = AuthenticationCredential(
        id=assertion.credential_id,
        raw_id=b64url_decode(assertion.credential_id),
        response=AuthenticatorAssertionResponse(
            client_data_json=assertion.client_data_json,
            authenticator_data=assertion.authenticator_data,
            signature=assertion.signature,
        ),
    )
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=expected.challenge,
            expected_rp_id=expected.rp_id,
            expected_origin=expected.origin,
            credential_public_key=public_key,
            credential_current_sign_count=stored_count,
            require_user_verification=True,
        )
    except WebAuthnException as exc:
        message = f"refusée par webauthn : {exc}"
        raise SignatureInvalidError(message) from None
    return verified.new_sign_count


def client_challenge(client_data_json: bytes) -> bytes:
    """Read the challenge of clientDataJSON, to find the stored one.

    Args:
        client_data_json: the bytes signed by the authenticator.

    Returns:
        The challenge, decoded.

    Raises:
        SignatureInvalidError: clientDataJSON or its challenge is malformed.
    """
    challenge = _client_data(client_data_json).get("challenge")
    if not isinstance(challenge, str):
        message = "clientDataJSON sans challenge"
        raise SignatureInvalidError(message)
    return b64url_decode(challenge)


def _client_data(client_data_json: bytes) -> dict[str, object]:
    """Decode clientDataJSON.

    Args:
        client_data_json: its bytes.

    Returns:
        The object.

    Raises:
        SignatureInvalidError: not a JSON object in UTF-8.
    """
    try:
        data = json.loads(client_data_json.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        message = "clientDataJSON illisible"
        raise SignatureInvalidError(message) from None
    if not isinstance(data, dict):
        message = "clientDataJSON n'est pas un objet"
        raise SignatureInvalidError(message)
    return data


def _check_client_data(client_data_json: bytes, expected: Expected) -> None:
    """Points 3 to 6: type, challenge in constant time, origin, cross-origin.

    Args:
        client_data_json: the bytes signed by the authenticator.
        expected: our challenge and origin.

    Raises:
        SignatureInvalidError: one of the points fails.
    """
    data = _client_data(client_data_json)
    reason = None
    if data.get("type") != "webauthn.get":
        reason = "type différent de webauthn.get"
    elif not hmac.compare_digest(
        client_challenge(client_data_json), expected.challenge
    ):
        reason = "challenge différent"
    elif data.get("origin") != expected.origin:
        reason = "origine différente"
    elif data.get("crossOrigin", False) is not False:
        reason = "crossOrigin présent"
    elif "topOrigin" in data:
        reason = "topOrigin présent"
    if reason is not None:
        raise SignatureInvalidError(reason)


def _check_flags(authenticator_data: bytes, rp_id: str) -> None:
    """Points 7 and 8: rpIdHash, and the UP and UV flags.

    Args:
        authenticator_data: the bytes signed by the authenticator.
        rp_id: the configured rp_id.

    Raises:
        SignatureInvalidError: too short, other rp_id, or a flag at 0.
    """
    if len(authenticator_data) < _MIN_AUTHENTICATOR_DATA:
        message = "authenticatorData trop court"
        raise SignatureInvalidError(message)
    rp_id_hash = hashlib.sha256(rp_id.encode("utf-8")).digest()
    if not hmac.compare_digest(authenticator_data[:_FLAGS_OFFSET], rp_id_hash):
        message = "rpIdHash différent"
        raise SignatureInvalidError(message)
    flags = authenticator_data[_FLAGS_OFFSET]
    if not flags & _FLAG_UP:
        message = "présence de l'utilisateur (UP) absente"
        raise SignatureInvalidError(message)
    if not flags & _FLAG_UV:
        message = "vérification de l'utilisateur (UV) absente"
        raise SignatureInvalidError(message)


def _check_algorithm(public_key: bytes) -> None:
    """Point 9: ES256 on P-256 (-7) or EdDSA on Ed25519 (-8), nothing else.

    The COSE key is read here, before webauthn, whose older releases raise
    KeyError, TypeError or AttributeError on a malformed key.

    Args:
        public_key: the COSE key of the credential.

    Raises:
        SignatureInvalidError: another algorithm or curve, or a malformed key.
    """
    try:
        key = parse_cbor(public_key)
    except WebAuthnException:
        key = None
    if not isinstance(key, dict) or _KTY not in key or _ALG not in key:
        message = "clé publique illisible"
        raise SignatureInvalidError(message)
    shape = (key.get(_KTY), key.get(_ALG), key.get(_CRV))
    coordinates = _COORDINATES.get(shape)
    if coordinates is None:
        message = f"algorithme {key.get(_ALG)} refusé"
        raise SignatureInvalidError(message)
    if any(
        not isinstance(key.get(name), bytes) or len(key[name]) != _COORDINATE
        for name in coordinates
    ):
        message = "clé publique illisible"
        raise SignatureInvalidError(message)
