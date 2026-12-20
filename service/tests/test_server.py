"""Sockets and the running service (R-ARC-2, R-ARC-3, R-ARC-4, T-ARC-1, T-API-1)."""

import asyncio
import grp
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest
from agent_support import serving
from service_support import Recorder, unix_get
from starlette.testclient import TestClient

from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.main import main
from angel_service.server import SocketError, bind_socket, quiet_server
from angel_service.service import run_service
from angel_service.state import Status
from angel_service.storage.records import NewRequest
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app

ORIGIN = "https://approve.example.org"


@pytest.fixture
def run_dir():
    """A short private folder: a socket path holds about 100 bytes at most."""
    path = Path(tempfile.mkdtemp(prefix="angel-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def service_config(data, write, run_dir, group):
    data["server"]["agent_socket"] = str(run_dir / "agent.sock")
    data["server"]["human_socket"] = str(run_dir / "human.sock")
    # Health tests Semaphore: a closed port of this machine, never the network.
    data["semaphore"]["url"] = "https://127.0.0.1:1"
    return write(data)


def _wait_for(*paths: Path) -> None:
    deadline = time.monotonic() + 15
    while not all(p.exists() for p in paths):
        assert time.monotonic() < deadline, "sockets absents"
        time.sleep(0.05)


def _ready(path: Path):
    """Health of the agent socket, once it listens: the file exists at bind."""
    deadline = time.monotonic() + 15
    while True:
        try:
            return unix_get(path, "/v1/health")
        except (ConnectionRefusedError, FileNotFoundError):
            assert time.monotonic() < deadline, "service muet"
            time.sleep(0.05)


def _start(config_file: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-m", "angel_service", "--config", str(config_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


# -- bind_socket -------------------------------------------------------------


def test_r_arc_3_socket_rights(run_dir: Path, group: str) -> None:
    sock = bind_socket(run_dir / "a.sock", group)
    try:
        info = (run_dir / "a.sock").stat()
        assert stat.S_ISSOCK(info.st_mode)
        assert stat.S_IMODE(info.st_mode) == 0o660
        assert info.st_gid == grp.getgrnam(group).gr_gid
    finally:
        sock.close()


def test_r_arc_3_old_socket_replaced(run_dir: Path, group: str) -> None:
    bind_socket(run_dir / "a.sock", group).close()
    bind_socket(run_dir / "a.sock", group).close()


@pytest.mark.parametrize("mode", [0o770, 0o707])
def test_r_arc_3_folder_writable_by_others(run_dir: Path, group: str, mode) -> None:
    run_dir.chmod(mode)
    with pytest.raises(SocketError, match="modifiable par d'autres"):
        bind_socket(run_dir / "a.sock", group)


def test_r_arc_3_folder_of_another_account(run_dir, group, monkeypatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: os.getuid() + 1)
    with pytest.raises(SocketError, match="autre compte"):
        bind_socket(run_dir / "a.sock", group)


def test_r_arc_3_folder_missing_or_a_link(run_dir: Path, group: str) -> None:
    with pytest.raises(SocketError, match="dossier inaccessible"):
        bind_socket(run_dir / "absent" / "a.sock", group)
    (run_dir / "lien").symlink_to(run_dir)
    with pytest.raises(SocketError, match="pas un dossier"):
        bind_socket(run_dir / "lien" / "a.sock", group)


def test_r_arc_3_not_a_socket_kept(run_dir: Path, group: str) -> None:
    (run_dir / "a.sock").write_text("x", encoding="utf-8")
    with pytest.raises(SocketError, match="n'est pas un socket"):
        bind_socket(run_dir / "a.sock", group)
    assert (run_dir / "a.sock").read_text(encoding="utf-8") == "x"


def test_r_arc_3_unknown_group(run_dir: Path) -> None:
    with pytest.raises(SocketError, match="groupe angel-absent inconnu"):
        bind_socket(run_dir / "a.sock", "angel-absent")


def test_r_arc_3_path_too_long(run_dir: Path, group: str) -> None:
    with pytest.raises(SocketError, match="création impossible"):
        bind_socket(run_dir / ("x" * 200), group)
    assert stat.S_IMODE(os.umask(0o022)) == 0o022


def test_r_rec_5_servers_leave_signals_alone() -> None:
    before = signal.getsignal(signal.SIGTERM)
    server = quiet_server(_ignore)
    with server.capture_signals():
        assert signal.getsignal(signal.SIGTERM) is before


# -- the applications --------------------------------------------------------


def test_t_api_1_routes_kept_apart(
    config_file, state_dir, database, journal_stream
) -> None:
    config = load_config(config_file)
    with serving(config_file, state_dir) as api:
        _routes_kept_apart(api.client, config, database, journal_stream)


def _routes_kept_apart(agent, config, database, journal_stream) -> None:
    human = TestClient(
        build_human_app(config, Worker(database), Journal(journal_stream), Recorder()),
        base_url=ORIGIN,
        headers={"X-Real-IP": "192.0.2.1", "Origin": ORIGIN},
    )
    for target in ["/", "/login", "/enroll", "/static/angel.js", "/requests/x"]:
        response = agent.get(target)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert agent.post("/api/login/options", json={}).status_code == 404
    assert agent.post("/v1/health").json()["error"]["code"] == "invalid_request"
    assert human.get("/v1/health").status_code == 404


async def _ignore(_request: object) -> None:
    """Stands for an application: never called."""


# -- the service, in this process --------------------------------------------


def test_t_arc_1_serve_and_stop(
    service_config, run_dir, database, journal_stream
) -> None:
    config = load_config(service_config)

    async def scenario():
        task = asyncio.create_task(
            run_service(config, database, Journal(journal_stream))
        )
        while True:
            try:
                reader, writer = await asyncio.open_unix_connection(
                    str(run_dir / "agent.sock")
                )
                break
            except (ConnectionRefusedError, FileNotFoundError):
                await asyncio.sleep(0.02)
        writer.write(
            b"GET /v1/health HTTP/1.1\r\nHost: angel\r\nConnection: close\r\n\r\n"
        )
        answer = await reader.read()
        writer.close()
        os.kill(os.getpid(), signal.SIGTERM)
        await task
        return answer

    answer = asyncio.run(scenario())
    assert answer.startswith(b"HTTP/1.1 200")
    assert not (run_dir / "agent.sock").exists()
    assert not (run_dir / "human.sock").exists()
    events = [
        json.loads(line)["event"] for line in journal_stream.getvalue().splitlines()
    ]
    assert events == ["service.started", "service.stopped"]


def test_r_rec_1_recovery_before_the_sockets(service_config, run_dir, fx) -> None:
    config = load_config(service_config)
    database, journal_stream, store = fx.database, fx.journal_stream, fx.store
    new = NewRequest("run", "agent-a", "1", "r", {"n": 1})
    request_id = store.create(new, fx.now).request.id

    async def scenario():
        task = asyncio.create_task(
            run_service(config, database, Journal(journal_stream))
        )
        while not (run_dir / "agent.sock").exists():
            await asyncio.sleep(0.02)
        os.kill(os.getpid(), signal.SIGTERM)
        await task

    asyncio.run(scenario())
    assert store.get(request_id).status == Status.REFUSED
    events = [
        json.loads(line)["event"] for line in journal_stream.getvalue().splitlines()
    ]
    assert events.index("recovery.action") < events.index("service.started")


def test_r_ops_2_main_stops_on_sigterm(service_config, run_dir, capsys) -> None:
    def stop_when_ready() -> None:
        _ready(run_dir / "agent.sock")
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=stop_when_ready, daemon=True).start()
    assert main(["--config", str(service_config)]) == 0
    assert "service.stopped" in capsys.readouterr().out


# -- the service, as production runs it --------------------------------------


def test_t_arc_1_real_process(service_config, run_dir, group) -> None:
    agent_sock, human_sock = run_dir / "agent.sock", run_dir / "human.sock"
    process = _start(service_config)
    try:
        _wait_for(agent_sock, human_sock)
        status, body = _ready(agent_sock)
        assert (status, body["status"]) == (200, "ok")
        for path in (agent_sock, human_sock):
            info = path.stat()
            assert stat.S_IMODE(info.st_mode) == 0o660
            assert info.st_gid == grp.getgrnam(group).gr_gid
        status, _ = unix_get(human_sock, "/login", {"X-Real-IP": "192.0.2.1"})
        assert status == 200
        second = _start(service_config)
        assert second.wait(timeout=15) == 3
        second.communicate()
        process.send_signal(signal.SIGTERM)
        assert process.wait(timeout=40) == 0
        assert not agent_sock.exists()
        assert not human_sock.exists()
    finally:
        process.kill()
        process.communicate()


def test_t_arc_1_restart_after_sigkill(service_config, run_dir) -> None:
    agent_sock = run_dir / "agent.sock"
    process = _start(service_config)
    try:
        _wait_for(agent_sock)
        process.kill()
        process.wait(timeout=15)
        assert agent_sock.exists()
    finally:
        process.communicate()
    again = _start(service_config)
    try:
        status, _ = _ready(agent_sock)
        assert status == 200
        again.send_signal(signal.SIGTERM)
        assert again.wait(timeout=40) == 0
    finally:
        again.kill()
        again.communicate()
