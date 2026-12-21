"""Command line of angel-mcp: R-MCP-7, R-MCP-25, and the journal (R-MCP-28)."""

import hashlib
import io
import json
import os
import re
import signal
import socket
import threading
import time
from pathlib import Path

import pytest
from fake_service import FakeService, serving

from angel_mcp import __version__
from angel_mcp import main as main_module
from angel_mcp.journal import Event, Journal
from angel_mcp.main import main, new_token


def test_r_mcp_25_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == __version__


def test_r_mcp_7_new_token(capsys, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["--new-token"]) == 0
    out = capsys.readouterr().out
    token = re.search(r"jeton : ([A-Za-z0-9_-]{43})\n", out).group(1)
    digest = hashlib.sha256(token.encode()).hexdigest()
    assert f'token_sha256 = "{digest}"' in out
    assert list(tmp_path.iterdir()) == []
    first, second = new_token(), new_token()
    assert first[0] != second[0]


def test_r_mcp_25_check_config(data, write, capsys) -> None:
    assert main(["--config", str(write(data)), "--check-config"]) == 0
    assert "2 agent(s)" in capsys.readouterr().out


def test_r_mcp_25_invalid_config_exits_2(data, write, capsys) -> None:
    data["mcp"]["listen"] = "0.0.0.0:8750"
    assert main(["--config", str(write(data))]) == 2
    assert "mcp.listen" in capsys.readouterr().err
    assert main([]) == 2


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _stop_when_listening(port: int) -> None:
    def stop() -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.02)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=stop, daemon=True).start()


def test_r_mcp_25_serve_then_stop_on_sigterm(data, write, capsys) -> None:
    port = _free_port()
    data["mcp"]["listen"] = f"127.0.0.1:{port}"
    _stop_when_listening(port)
    assert main(["--config", str(write(data))]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event["event"] for event in events] == ["mcp.started", "mcp.stopped"]
    assert events[0]["code"] is None
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL


def test_r_mcp_26_starts_without_the_service(data, write, capsys) -> None:
    port = _free_port()
    data["mcp"]["listen"] = f"[::1]:{port}"
    data["mcp"]["allowed_hosts"] = [f"[::1]:{port}"]
    with socket.socket(socket.AF_INET6) as probe:
        try:
            probe.bind(("::1", port))
        except OSError:
            pytest.skip("pas d'IPv6 de bouclage")

    def stop() -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("::1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.02)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=stop, daemon=True).start()
    assert main(["--config", str(write(data))]) == 0
    assert '"mcp.started"' in capsys.readouterr().out


def test_r_mcp_25_address_in_use_exits_1(data, write, capsys) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        data["mcp"]["listen"] = f"127.0.0.1:{port}"
        assert main(["--config", str(write(data))]) == 1
    assert "écoute impossible" in capsys.readouterr().err


MAJOR = int(__version__.split(".")[0])


@pytest.mark.parametrize(
    ("version", "code"),
    [
        (f"{MAJOR}.9.1", None),
        (f"{MAJOR + 1}.0.0", "version_mismatch"),
        (f"{MAJOR - 1}.9.0", "version_mismatch") if MAJOR > 0 else ("0.0.1", None),
    ],
)
def test_version_of_the_service(data, write, capsys, version, code) -> None:
    port = _free_port()
    data["mcp"]["listen"] = f"127.0.0.1:{port}"
    fake = FakeService()
    fake.version = version
    with serving(fake, Path(data["mcp"]["service_socket"])):
        _stop_when_listening(port)
        assert main(["--config", str(write(data))]) == 0
    started = json.loads(capsys.readouterr().out.splitlines()[0])
    assert started["code"] == code
    assert started["level"] == ("warning" if code else "info")


def test_r_mcp_25_failed_start_is_an_error(data, write, monkeypatch) -> None:
    class Broken:
        def lifespan(self):
            return self

        async def __aenter__(self):
            message = "démarrage impossible"
            raise RuntimeError(message)

        async def __aexit__(self, *_exc):
            return None

    monkeypatch.setattr(main_module, "build_app", lambda *_: Broken())
    data["mcp"]["listen"] = f"127.0.0.1:{_free_port()}"
    path = str(write(data))
    with pytest.raises(RuntimeError, match="démarrage impossible"):
        main(["--config", path])


def test_r_mcp_28_journal_line() -> None:
    stream = io.StringIO()
    Journal(stream).emit(
        Event.CALL_FINISHED, agent="agent-a", tool="sema_run", code=None
    )
    line = json.loads(stream.getvalue())
    assert line["event"] == "call.finished"
    assert (line["agent"], line["tool"], line["code"], line["level"]) == (
        "agent-a",
        "sema_run",
        None,
        "info",
    )
    assert line["ts"].endswith("Z")
