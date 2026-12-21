"""``angel ping``: follow the restarts of a fleet (specification-cli.md §9)."""

import asyncio
import dataclasses
import sys
import time
from collections.abc import Callable

from angel_cli.errors import UsageError
from angel_cli.ping.display import angel, changes, row, totals
from angel_cli.ping.inventory import UNKNOWN, address, read_inventory
from angel_cli.ping.monitor import Change, State, observe, ping_once
from angel_cli.process import Runner
from angel_cli.session import Session

HIDE = "\x1b[?25l"
SHOW = "\x1b[?25h"
HOME = "\x1b[H\x1b[2J"


@dataclasses.dataclass(frozen=True)
class Options:
    """The options of ``angel ping``."""

    interval: float
    timeout: int
    only: tuple[str, ...]
    sort: str
    ticks: int


async def _measure(
    program: str, states: list[State], milliseconds: int
) -> list[float | None]:
    """Ping every host at once.

    Args:
        program: the path of ``ping``.
        states: the hosts.
        milliseconds: the timeout of each ping.

    Returns:
        One delay per host, None without answer.
    """

    async def one(state: State) -> float | None:
        """Ping one host, unless it has no address."""
        if state.target == UNKNOWN:
            return None
        return await ping_once(program, state.target, milliseconds)

    return list(await asyncio.gather(*(one(state) for state in states)))


def _states(session: Session, options: Options) -> list[State]:
    """The hosts to follow, with their address.

    Args:
        session: the command's context.
        options: the options.

    Returns:
        Their states, sorted.

    Raises:
        UsageError: no host left.
    """
    ping = session.config.need(session.config.ping, "ping")
    hosts = read_inventory(session.config.root / ping.inventory, ping.group_pattern)
    if options.only:
        hosts = [host for host in hosts if host.name in options.only]
    if not hosts:
        message = "aucun hôte à suivre dans l'inventaire"
        raise UsageError(message)
    key: Callable[[State], tuple[object, ...]] = (
        (lambda s: (s.host.name,))
        if options.sort == "alpha"
        else (lambda s: (s.host.wave, s.host.name))
    )
    return sorted(
        (State(host, address(host, ping.dns_suffixes)) for host in hosts), key=key
    )


def _screen(
    states: list[State], log: list[Change], tick: int, *, terminal: bool
) -> str:
    """The screen after a measure.

    Args:
        states: the hosts.
        log: the changes so far.
        tick: the number of the measure.
        terminal: full screen with colors, or plain output.

    Returns:
        The text to write.
    """
    now = time.time()
    head = [*(angel(tick) if terminal else []), totals(states), ""]
    body = [row(state, now, color=terminal) for state in states]
    return "\n".join([*head, *body, "", *changes(log)]) + "\n"


def run_ping(session: Session, options: Options) -> None:
    """Measure every interval; Ctrl-C shows the cursor again, then the log (R-PNG-5).

    Args:
        session: the command's context.
        options: the options.
    """
    states = _states(session, options)
    program = Runner.tool("ping")
    terminal = sys.stdout.isatty()
    log: list[Change] = []
    tick = 0
    if terminal:
        sys.stdout.write(HIDE)
    try:
        while options.ticks == 0 or tick < options.ticks:
            delays = asyncio.run(_measure(program, states, options.timeout))
            now = time.time()
            log += [
                c
                for s, d in zip(states, delays, strict=True)
                if (c := observe(s, d, now))
            ]
            sys.stdout.write(
                (HOME if terminal else "")
                + _screen(states, log, tick, terminal=terminal)
            )
            sys.stdout.flush()
            tick += 1
            if options.ticks == 0 or tick < options.ticks:
                time.sleep(options.interval)
    except KeyboardInterrupt:
        pass
    finally:
        if terminal:
            sys.stdout.write(SHOW)
        sys.stdout.write("\n".join(["changements :", *changes(log)]) + "\n")
