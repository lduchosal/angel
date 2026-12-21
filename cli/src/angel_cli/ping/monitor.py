"""Measures and states of the hosts (R-PNG-3, R-PNG-4)."""

import asyncio
import dataclasses
import math
import re
import sys

from angel_cli.ping.inventory import UNKNOWN, Host

TIME = re.compile(r"time[=<]([0-9.]+) ?ms", re.ASCII)
UP = "up"
DOWN = "down"
HISTORY = 40


def wait_option(milliseconds: int, platform: str | None = None) -> str:
    """The value of ``ping -W``: milliseconds on FreeBSD and macOS, seconds on Linux.

    Args:
        milliseconds: the timeout.
        platform: ``sys.platform`` by default.

    Returns:
        The value to give.
    """
    if (platform or sys.platform).startswith("linux"):
        return str(max(1, math.ceil(milliseconds / 1000)))
    return str(milliseconds)


async def ping_once(program: str, target: str, milliseconds: int) -> float | None:
    """Ping one address once.

    Args:
        program: the path of ``ping``.
        target: the address.
        milliseconds: the timeout.

    Returns:
        The delay in milliseconds, or None when there is no answer.
    """
    process = await asyncio.create_subprocess_exec(
        program,
        "-c",
        "1",
        "-W",
        wait_option(milliseconds),
        "--",
        target,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    output, _ = await process.communicate()
    if process.returncode != 0:
        return None
    found = TIME.search(output.decode("ascii", errors="replace"))
    return float(found.group(1)) if found else 0.0


@dataclasses.dataclass
class State:
    """What is known of one host."""

    host: Host
    target: str
    status: str = UNKNOWN
    delay: float | None = None
    since: float = 0.0
    restarts: int = 0
    history: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(frozen=True)
class Change:
    """A change of state, for the log at the bottom."""

    at: float
    name: str
    status: str


def observe(state: State, delay: float | None, now: float) -> Change | None:
    """Record one measure.

    A restart is a return after an observed stop; a host never seen up stays
    ``n/a`` (R-PNG-3).

    Args:
        state: the host's state.
        delay: the delay, or None without answer.
        now: the time of the measure.

    Returns:
        The change of state, if any.
    """
    if state.target == UNKNOWN:
        state.history = [*state.history, UNKNOWN][-HISTORY:]
        return None
    previous = state.status
    if delay is not None:
        status = UP
    elif previous in {UP, DOWN}:
        status = DOWN
    else:
        status = UNKNOWN
    state.delay = delay
    state.history = [*state.history, status][-HISTORY:]
    if status == previous:
        return None
    if previous == DOWN and status == UP:
        state.restarts += 1
    state.status = status
    state.since = now
    return Change(now, state.host.name, status)
