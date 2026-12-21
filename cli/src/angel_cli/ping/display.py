"""The screen of ``angel ping`` (R-PNG-2, annexe A)."""

import time
from collections.abc import Sequence
from itertools import starmap

from angel_cli.ping.inventory import UNKNOWN
from angel_cli.ping.monitor import DOWN, UP, Change, State

FRAMES = (
    (
        "......YYYY......",
        "................",
        "......FFFF......",
        ".....FEFFEF.....",
        "W....FFFFFF....W",
        "WW....FFFF....WW",
        "WWW..RRRRRR..WWW",
        "WWWW.RRRRRR.WWWW",
        "WW..RRRRRRRR..WW",
        "W...RRRRRRRR...W",
        "....RRRRRRRR....",
        "...RRRRRRRRRR...",
    ),
    (
        "......yyyy......",
        "................",
        "......FFFF......",
        "w....FEFFEF....w",
        "ww...FFFFFF...ww",
        "www...FFFF...www",
        "wwww.RRRRRR.wwww",
        "ww...RRRRRR...ww",
        "w...RRRRRRRR...w",
        "....RRRRRRRR....",
        "....RRRRRRRR....",
        "...RRRRRRRRRR...",
    ),
)
PALETTE = {"Y": 220, "y": 227, "F": 224, "E": 16, "R": 255, "W": 195, "w": 159}
RESET = "\x1b[0m"
BLOCKS = {UP: ("█", 34), DOWN: ("█", 160), UNKNOWN: ("·", 244)}
LABELS = {UP: "en marche", DOWN: "arrêté", UNKNOWN: "n/a"}
LOG_SIZE = 6


def _cell(top: str, bottom: str) -> str:
    """Two pixels in one character: ``▀``, text color on top, background below.

    Args:
        top: the upper pixel, ``.`` when transparent.
        bottom: the lower pixel.

    Returns:
        The character with its colors.
    """
    if top == bottom == ".":
        return " "
    if top == ".":
        return f"\x1b[38;5;{PALETTE[bottom]}m▄{RESET}"
    background = "" if bottom == "." else f"\x1b[48;5;{PALETTE[bottom]}m"
    return f"\x1b[38;5;{PALETTE[top]}m{background}▀{RESET}"


def angel(tick: int) -> list[str]:
    """The angel, one image per measure, alternating.

    Args:
        tick: the number of the measure.

    Returns:
        Six lines of colored text.
    """
    frame = FRAMES[tick % 2]
    return [
        "".join(starmap(_cell, zip(upper, lower, strict=True)))
        for upper, lower in zip(frame[::2], frame[1::2], strict=True)
    ]


def _duration(seconds: float) -> str:
    """A short duration, such as ``3 min 05 s``.

    Args:
        seconds: the duration.

    Returns:
        The text.
    """
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest:02d} s" if minutes else f"{rest} s"


def row(state: State, now: float, *, color: bool) -> str:
    """One line per host: wave, name, state, delay or downtime, restarts, history.

    Args:
        state: the host.
        now: the time.
        color: colored blocks, on a terminal only.

    Returns:
        The line.
    """
    if state.status == UP and state.delay is not None:
        measure = f"{state.delay:.1f} ms"
    elif state.status == DOWN:
        measure = f"arrêté depuis {_duration(now - state.since)}"
    else:
        measure = ""
    blocks = []
    for status in state.history:
        block, code = BLOCKS[status]
        blocks.append(f"\x1b[38;5;{code}m{block}{RESET}" if color else block)
    return (
        f"{state.host.wave:>3}  {state.host.name:<24} {LABELS[state.status]:<10}"
        f" {measure:<24} {state.restarts:>3}  {''.join(blocks)}"
    )


def totals(states: Sequence[State]) -> str:
    """The totals of the header.

    Args:
        states: the hosts.

    Returns:
        Such as ``12 hôtes : 10 en marche, 1 arrêté, 1 n/a``.
    """
    count = {status: sum(s.status == status for s in states) for status in LABELS}
    return (
        f"{len(states)} hôtes : {count[UP]} en marche, {count[DOWN]} arrêté(s),"
        f" {count[UNKNOWN]} n/a"
    )


def changes(log: Sequence[Change]) -> list[str]:
    """The last changes of state, for the bottom of the screen.

    Args:
        log: every change so far.

    Returns:
        The last six, one line each.
    """
    return [
        f"{time.strftime('%H:%M:%S', time.localtime(c.at))}  {c.name} {LABELS[c.status]}"
        for c in log[-LOG_SIZE:]
    ]
