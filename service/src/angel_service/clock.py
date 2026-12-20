"""Time and identifiers: UTC dates to the second, UUID version 7 (§5.1)."""

import datetime
import secrets
import uuid

_UUID7_VERSION = 0x7000
_RFC_4122_VARIANT = 0x8000_0000_0000_0000


def utc_now() -> datetime.datetime:
    """Return the current time in UTC, to the second.

    Returns:
        An aware datetime without microseconds.
    """
    return datetime.datetime.now(datetime.UTC).replace(microsecond=0)


def stamp(moment: datetime.datetime) -> str:
    """Format a date as RFC 3339, UTC, to the second, with the suffix Z.

    Args:
        moment: an aware datetime.

    Returns:
        For example 2026-01-15T10:00:00Z.

    Raises:
        ValueError: the datetime has no time zone.
    """
    if moment.tzinfo is None:
        message = "date sans fuseau horaire"
        raise ValueError(message)
    return moment.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def uuid7(moment: datetime.datetime) -> uuid.UUID:
    """Draw a UUID version 7 (RFC 9562): 48-bit milliseconds, then random bits.

    Args:
        moment: an aware datetime, the source of the timestamp.

    Returns:
        A new identifier.
    """
    milliseconds = int(moment.timestamp() * 1000) & ((1 << 48) - 1)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    value = (
        (milliseconds << 80)
        | ((_UUID7_VERSION | rand_a) << 64)
        | _RFC_4122_VARIANT
        | rand_b
    )
    return uuid.UUID(int=value)
