"""The ansible inventory, INI format, and the address of each host (R-PNG-1)."""

import contextlib
import dataclasses
import ipaddress
import re
import socket
from pathlib import Path

from angel_cli.errors import UsageError

RANGE = re.compile(r"\[(\d+|[a-z]):(\d+|[a-z])\]", re.ASCII)
UNKNOWN = "n/a"


@dataclasses.dataclass(frozen=True)
class Host:
    """A host of an update group."""

    name: str
    wave: int
    ansible_host: str | None


def _expand(pattern: str) -> list[str]:
    """Expand the ranges of a host pattern, such as ``web[01:03]``.

    Args:
        pattern: the name, with ranges or not.

    Returns:
        The names.

    Raises:
        UsageError: a range that goes backwards.
    """
    found = RANGE.search(pattern)
    if found is None:
        return [pattern]
    start, end = found.groups()
    if start.isdigit() and end.isdigit():
        if int(start) > int(end):
            message = f"plage décroissante dans l'inventaire : {pattern}"
            raise UsageError(message)
        width = len(start) if start.startswith("0") else 0
        values = [str(n).zfill(width) for n in range(int(start), int(end) + 1)]
    elif start.isalpha() and end.isalpha() and start <= end:
        values = [chr(c) for c in range(ord(start), ord(end) + 1)]
    else:
        message = f"plage invalide dans l'inventaire : {pattern}"
        raise UsageError(message)
    head, tail = pattern[: found.start()], pattern[found.end() :]
    return [name for value in values for name in _expand(head + value + tail)]


def _variables(words: list[str]) -> dict[str, str]:
    """The ``key=value`` variables of a host line.

    Args:
        words: the words after the host pattern.

    Returns:
        The variables.
    """
    pairs = (word.partition("=") for word in words if "=" in word)
    return {key: value for key, _, value in pairs}


def read_inventory(path: Path, group_pattern: re.Pattern[str]) -> list[Host]:
    """Hosts of the groups matching ``group_pattern``, with their wave.

    A host in several update groups keeps its first wave.

    Args:
        path: the inventory, INI format.
        group_pattern: its one group captures the wave.

    Returns:
        The hosts, in the order of the inventory.

    Raises:
        UsageError: unreadable inventory.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        message = f"inventaire illisible : {path}"
        raise UsageError(message) from None
    hosts: dict[str, Host] = {}
    wave: int | None = None
    for raw in lines:
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("[") and line.endswith("]"):
            found = group_pattern.fullmatch(line[1:-1])
            wave = int(found.group(1)) if found else None
            continue
        if wave is None:
            continue
        pattern, *words = line.split()
        variables = _variables(words)
        for name in _expand(pattern):
            hosts.setdefault(name, Host(name, wave, variables.get("ansible_host")))
    return list(hosts.values())


def address(host: Host, suffixes: tuple[str, ...]) -> str:
    """The address to ping: ``ansible_host`` if an IP, else the name with a suffix.

    Args:
        host: the host.
        suffixes: DNS suffixes, tried in order; empty for the name alone.

    Returns:
        An IP address, or ``n/a`` when no name resolves.
    """
    if host.ansible_host is not None:
        with contextlib.suppress(ValueError):
            return str(ipaddress.ip_address(host.ansible_host))
    for suffix in suffixes:
        name = f"{host.name}.{suffix}" if suffix else host.name
        try:
            found = socket.getaddrinfo(name, None, type=socket.SOCK_RAW)
        except (OSError, UnicodeError):
            continue
        if found:
            return str(found[0][4][0])
    return UNKNOWN
