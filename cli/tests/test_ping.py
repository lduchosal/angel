"""``angel ping`` (§9, annexe A): T-PNG-1 to 3."""

import io
import re
import socket
from pathlib import Path

import pytest
from cli_support import Fakes, Meta

from angel_cli.errors import UsageError
from angel_cli.ping import command, inventory, monitor
from angel_cli.ping.display import FRAMES, PALETTE, angel, changes, row, totals
from angel_cli.ping.inventory import UNKNOWN, Host, address, read_inventory
from angel_cli.ping.monitor import DOWN, UP, State, observe, wait_option
from angel_cli.session import Session

PATTERN = re.compile(r"update_(\d+)")
INVENTORY = """
# commentaire
; autre commentaire
[web]
ignored

[update_2]
web[01:03].example.org
db1 ansible_host=192.0.2.10 ansible_user=root

[update_1]
cache[a:b] ansible_host=cache.example.org
db1

[update_x]
autre
"""
FAKE_PING = """#!/bin/sh
printf '%s\\n' "ping $*" >> "$ANGEL_TEST_LOG"
target="$6"
case "$(cat "$ANGEL_TEST_DIR/up" 2>/dev/null)" in
  *"$target"*) echo "64 bytes from $target: icmp_seq=0 ttl=64 time=1.25 ms"; exit 0;;
esac
exit 2
"""


def _inventory(folder: Path, text: str = INVENTORY) -> Path:
    path = folder / "hosts"
    path.write_text(text, encoding="utf-8")
    return path


def test_t_png_1_inventory(tmp_path: Path) -> None:
    hosts = read_inventory(_inventory(tmp_path), PATTERN)
    assert [(h.name, h.wave, h.ansible_host) for h in hosts] == [
        ("web01.example.org", 2, None),
        ("web02.example.org", 2, None),
        ("web03.example.org", 2, None),
        ("db1", 2, "192.0.2.10"),
        ("cachea", 1, "cache.example.org"),
        ("cacheb", 1, "cache.example.org"),
    ]


@pytest.mark.parametrize("text", ["[update_1]\nweb[3:1]\n", "[update_1]\nweb[1:b]\n"])
def test_t_png_1_bad_range(tmp_path: Path, text: str) -> None:
    path = _inventory(tmp_path, text)
    with pytest.raises(UsageError, match="plage"):
        read_inventory(path, PATTERN)


def test_t_png_1_unreadable_inventory(tmp_path: Path) -> None:
    with pytest.raises(UsageError, match="illisible"):
        read_inventory(tmp_path / "absent", PATTERN)


def test_r_png_1_address(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def resolve(name: str, *_args: object, **_kwargs: object) -> list[tuple]:
        asked.append(name)
        if name == "web.dmz.example.org":
            return [(socket.AF_INET, 0, 0, "", ("198.51.100.7", 0))]
        raise socket.gaierror

    monkeypatch.setattr(inventory.socket, "getaddrinfo", resolve)
    suffixes = ("lan.example.org", "dmz.example.org", "")
    assert address(Host("db", 1, "192.0.2.10"), suffixes) == "192.0.2.10"
    assert address(Host("web", 1, "nom.example.org"), suffixes) == "198.51.100.7"
    assert asked == ["web.lan.example.org", "web.dmz.example.org"]
    assert address(Host("inconnu", 1, None), suffixes) == UNKNOWN
    assert asked[-1] == "inconnu"


def test_t_png_2_stop_then_return() -> None:
    """R-PNG-3."""
    state = State(Host("web", 1, None), "192.0.2.1")
    log = [
        observe(state, delay, now) for now, delay in enumerate([1.0, None, None, 2.0])
    ]
    assert state.restarts == 1
    assert [c.status for c in log if c] == [UP, DOWN, UP]
    assert state.history == [UP, DOWN, DOWN, UP]


def test_t_png_2_never_up() -> None:
    """R-PNG-3."""
    never = State(Host("web", 1, None), "192.0.2.1")
    unknown = State(Host("x", 1, None), UNKNOWN)
    for now in range(3):
        assert observe(never, None, now) is None
        assert observe(unknown, None, now) is None
    assert (never.status, never.restarts) == (UNKNOWN, 0)
    assert unknown.history == [UNKNOWN] * 3


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("freebsd14", "1500"), ("darwin", "1500"), ("linux", "2"), ("linux", "1")],
)
def test_t_png_3_wait_unit(platform: str, expected: str) -> None:
    """R-PNG-4."""
    milliseconds = 1500 if expected != "1" else 200
    assert wait_option(milliseconds, platform) == expected


def test_display() -> None:
    """R-PNG-2."""
    lines = angel(0)
    assert len(lines) == len(FRAMES[0]) // 2
    assert "▀" in lines[0]
    assert "\x1b[38;5;220m" in lines[0]
    assert angel(1) != lines
    assert all(
        c in PALETTE or c == "." for frame in FRAMES for line in frame for c in line
    )
    state = State(Host("web", 3, None), "192.0.2.1", DOWN, None, 0.0, 2, [UP, DOWN])
    plain = row(state, 125.0, color=False)
    assert plain.split() == [
        "3",
        "web",
        "arrêté",
        "arrêté",
        "depuis",
        "2",
        "min",
        "05",
        "s",
        "2",
        "██",
    ]
    assert "\x1b[" in row(state, 125.0, color=True)
    state.status, state.delay = UP, 1.25
    assert "1.2 ms" in row(state, 0.0, color=False)
    assert totals([state]) == "1 hôtes : 1 en marche, 0 arrêté(s), 0 n/a"
    assert len(changes([monitor.Change(0.0, "web", UP)] * 9)) == 6


def test_ping_command(meta: Meta, fakes: Fakes, run, monkeypatch) -> None:
    """R-PNG-5 : hors d'un terminal, aucune séquence de contrôle."""
    _inventory(
        meta.root,
        "[update_1]\nup ansible_host=192.0.2.1\ndown ansible_host=192.0.2.2\n",
    )
    meta.write('[ping]\ninventory = "hosts"\ngroup_pattern = "update_(\\\\d+)"\n')
    fake = fakes.folder / "ping"
    fake.write_text(FAKE_PING, encoding="utf-8")
    fake.chmod(0o755)
    (fakes.folder / "up").write_text("192.0.2.1", encoding="utf-8")
    monkeypatch.setattr(monitor.sys, "platform", "linux")
    result = run("ping", "--ticks", "2", "--interval", "0", "--timeout", "1500")
    assert result.exit_code == 0, result.output
    assert "\x1b" not in result.output
    assert "2 hôtes : 1 en marche, 0 arrêté(s), 1 n/a" in result.output
    assert "ping -c 1 -W 2 -- 192.0.2.1" in fakes.calls("ping")
    assert result.output.rstrip().splitlines()[-1].endswith("up en marche")
    only = run("ping", "--ticks", "1", "--interval", "0", "--only", "down")
    assert "1 hôtes" in only.output
    none = run("ping", "--ticks", "1", "--only", "personne")
    assert none.exit_code == 2


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_r_png_5_ctrl_c_shows_the_cursor_then_the_log(
    meta: Meta, fakes: Fakes, monkeypatch
) -> None:
    _inventory(meta.root, "[update_1]\nup ansible_host=192.0.2.1\n")
    meta.write('[ping]\ninventory = "hosts"\ngroup_pattern = "update_(\\\\d+)"\n')
    fake = fakes.folder / "ping"
    fake.write_text(FAKE_PING, encoding="utf-8")
    fake.chmod(0o755)
    (fakes.folder / "up").write_text("192.0.2.1", encoding="utf-8")
    screen = _Terminal()
    monkeypatch.setattr(command.sys, "stdout", screen)

    def interrupted(_seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(command.time, "sleep", interrupted)
    command.run_ping(Session.here(), command.Options(1.0, 1000, (), "alpha", 0))
    shown = screen.getvalue()
    assert shown.startswith(command.HIDE + command.HOME)
    assert "▀" in shown
    tail = shown.split(command.SHOW, 1)[1]
    assert tail.startswith("changements :\n")
    assert "up en marche" in tail
