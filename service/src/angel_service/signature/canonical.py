"""Canonical JSON form of a payload, and its fingerprint (R-CAN-1 to 3)."""

import hashlib
import json

MAX_SAFE_INTEGER = 2**53 - 1


class CanonicalError(ValueError):
    """A value has no canonical form: float, key not ASCII, integer too large."""


def canonical_bytes(value: object) -> bytes:
    """Encode a payload in canonical form (R-CAN-1, R-CAN-2).

    Args:
        value: a JSON value made of dicts, lists, strings, integers, booleans
            and None.

    Returns:
        UTF-8 JSON, sorted keys, no spaces, non-ASCII characters unescaped.
    """
    _check(value, "$")
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def load_canonical(data: bytes) -> object:
    """Decode stored canonical bytes, refusing any other encoding (R-CAN-3).

    Args:
        data: the bytes read from storage.

    Returns:
        The decoded value.

    Raises:
        CanonicalError: the bytes are not exactly the canonical form of
            their value.
    """
    try:
        value: object = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        message = f"JSON illisible : {exc}"
        raise CanonicalError(message) from None
    if canonical_bytes(value) != data:
        message = "octets non canoniques"
        raise CanonicalError(message)
    return value


def sha256(data: bytes) -> bytes:
    """Return the 32-byte SHA-256 digest of canonical bytes.

    Args:
        data: canonical bytes.

    Returns:
        The raw digest.
    """
    return hashlib.sha256(data).digest()


def _check(value: object, path: str) -> None:
    """Refuse what has no canonical form, anywhere in the value.

    Args:
        value: the value to check.
        path: its location, for the error message.

    Raises:
        CanonicalError: float, other type, integer out of range, or invalid
            string.
    """
    if isinstance(value, dict):
        _check_object(value, path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]")
    elif isinstance(value, bool) or value is None:
        return
    elif isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            message = f"{path} : entier hors de ±(2^53-1)"
            raise CanonicalError(message)
    elif isinstance(value, str):
        _check_string(value, path)
    else:
        message = f"{path} : type {type(value).__name__} refusé"
        raise CanonicalError(message)


def _check_object(value: dict[object, object], path: str) -> None:
    """Refuse an object whose keys are not ASCII strings.

    Args:
        value: the object.
        path: its location, for the error message.

    Raises:
        CanonicalError: a key is not an ASCII string.
    """
    for key, item in value.items():
        if not isinstance(key, str) or not key.isascii():
            message = f"{path} : clé {key!r} non ASCII"
            raise CanonicalError(message)
        _check(item, f"{path}.{key}")


def _check_string(value: str, path: str) -> None:
    """Refuse a string that UTF-8 cannot encode (lone surrogate).

    Args:
        value: the string.
        path: its location, for the error message.

    Raises:
        CanonicalError: the string is not valid Unicode text.
    """
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        message = f"{path} : chaîne non encodable en UTF-8"
        raise CanonicalError(message) from None
