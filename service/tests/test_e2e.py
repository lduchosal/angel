"""T-E2E-1 for a run and a merge: an agent deposits through angel-mcp, a human signs on
human.sock, the request ends done.

The service is wired as in production (agent_side, both apps on their Unix sockets).
Semaphore is a fake; svn is a fake for the run, the real one on svnserve for the merge.
"""

import asyncio
import contextlib
import hashlib
import io
import re
import shutil
import signal
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import tomli_w
import uvicorn
from agent_support import GatedSvn
from fake_semaphore import FakeSemaphore
from mcp_support import TOKENS, running, synchronous
from service_support import Authenticator, credential_json, with_keys
from svn_support import SVN, Served, on_branch, put

from angel_service.agent.app import build_agent_app
from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.run.prepare import Sources
from angel_service.service import agent_side
from angel_service.signature.assertion import b64url_decode
from angel_service.sources.semaphore import Semaphore
from angel_service.sources.svn import Svn
from angel_service.storage.database import open_database
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app

ORIGIN = "https://approve.example.org"
ALICE = Authenticator()
DONE = {"done", "failed", "unknown", "stale", "refused", "expired", "cancelled"}


@pytest.fixture
def run_dir() -> Iterator[Path]:
    """A short private folder: a socket path holds about 100 bytes at most."""
    path = Path(tempfile.mkdtemp(prefix="angel-e2e-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@contextlib.contextmanager
def service(
    config_file: Path, state_dir: Path, *, real_svn: bool = False
) -> Iterator[FakeSemaphore]:
    """Angel-service, both sockets served from one loop, as run_service does."""
    config = load_config(config_file)
    connection = open_database(state_dir)
    worker = Worker(connection)
    journal = Journal(io.StringIO())
    fake = FakeSemaphore()
    semaphore = Semaphore(config.semaphore, transport=fake.transport())
    svn = Svn(config.svn, state_dir / "svn") if real_svn else GatedSvn()
    sources = Sources(config, semaphore, svn)  # type: ignore[arg-type] -- svn simulé
    side = agent_side(config, worker, journal, sources)
    apps = [
        (build_agent_app(side), config.server.agent_socket),
        (
            build_human_app(config, worker, journal, side.runs),
            config.server.human_socket,
        ),
    ]
    servers = [
        uvicorn.Server(
            uvicorn.Config(app, uds=str(path), log_level="critical", lifespan="off")
        )
        for app, path in apps
    ]

    async def serve() -> None:
        try:
            await asyncio.gather(*(server.serve() for server in servers))
        finally:
            await side.preparations.stop()
            await side.runs.stop()
            await semaphore.close()

    thread = threading.Thread(target=asyncio.run, args=(serve(),), daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not all(server.started for server in servers):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    try:
        yield fake
    finally:
        for server in servers:
            server.handle_exit(signal.SIGTERM, None)
        thread.join(10)
        worker.close()
        connection.close()


def human(socket: Path) -> httpx.Client:
    """A browser behind nginx: the origin and the address of the client."""
    return httpx.Client(
        transport=httpx.HTTPTransport(uds=str(socket)),
        base_url="http://approve.example.org",
        headers={"Origin": ORIGIN, "X-Real-IP": "192.0.2.10"},
        trust_env=False,
    )


def login_and_sign(browser: httpx.Client, request_id: str) -> dict:
    """Log in with Alice's key, read the page, sign what it shows."""
    options = browser.post("/api/login/options", json={}).json()
    assertion = ALICE.sign(b64url_decode(options["challenge"]))
    logged = browser.post("/api/login", json=credential_json(assertion))
    assert logged.json() == {"user": "alice"}
    # Le cookie __Host- est Secure : le navigateur l'envoie en HTTPS, ici
    # c'est le test qui le recopie.
    browser.headers["Cookie"] = logged.headers["set-cookie"].split(";")[0]
    page = browser.get(f"/requests/{request_id}").text
    digest = re.search(r'data-payload-sha256="([0-9a-f]{64})"', page).group(1)
    challenge = browser.post(
        f"/api/requests/{request_id}/challenge", json={"payload_sha256": digest}
    ).json()
    assertion = ALICE.sign(b64url_decode(challenge["challenge"]))
    approved = browser.post(
        f"/api/requests/{request_id}/approve", json=credential_json(assertion)
    )
    return approved.json()


def mcp_config(path: Path, agent_socket: Path) -> Path:
    path.write_text(
        tomli_w.dumps(
            {
                "mcp": {
                    "listen": "127.0.0.1:8750",
                    "allowed_hosts": ["127.0.0.1:8750"],
                    "service_socket": str(agent_socket),
                    "request_timeout_seconds": 55,
                },
                "agents": [
                    {
                        "name": "agent-a",
                        "token_sha256": hashlib.sha256(
                            TOKENS["agent-a"].encode()
                        ).hexdigest(),
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


async def finished(agent, state: dict) -> dict:
    """The state of a request once it has ended, read as an agent does."""
    deadline = time.monotonic() + 60
    while state["status"] not in DONE:
        assert time.monotonic() < deadline
        read = await agent.call_tool(
            "angel_status", {"request_id": state["id"], "wait_seconds": 5}
        )
        state = read.structured_content
    return state


@synchronous
async def test_t_e2e_1_run(data, write, run_dir, state_dir, tmp_path) -> None:
    data["server"]["agent_socket"] = str(run_dir / "agent.sock")
    data["server"]["human_socket"] = str(run_dir / "human.sock")
    data["semaphore"]["poll_interval_seconds"] = 1
    config_file = write(with_keys(data, {"alice": [ALICE]}))
    agent_socket = run_dir / "agent.sock"
    with (
        service(config_file, state_dir) as fake,
        running(
            mcp_config(tmp_path / "mcp.toml", agent_socket), 55, fake_service=False
        ) as mcp,
    ):
        fake.progress = ["running", "success"]
        fake.outputs[7712] = [{"output": "ok: [web1.example.org]"}]
        async with mcp.client("agent-a") as agent:
            deposited = await agent.call_tool(
                "sema_run",
                {
                    "task": "1400",
                    "reason": "Vérifier le nouveau vhost",
                    "template": "deploy-web",
                    "limit": ["web1.example.org"],
                    "check": True,
                    "diff": True,
                },
            )
            state = deposited.structured_content
            assert not deposited.is_error, state
            assert state["status"] == "pending"
            assert state["url"] == f"{ORIGIN}/requests/{state['id']}"

            with human(run_dir / "human.sock") as browser:
                assert await asyncio.to_thread(
                    login_and_sign, browser, state["id"]
                ) == {"status": "approved"}

            state = await finished(agent, state)
            assert state["status"] == "done", state
            assert state["approved_by"] == "alice"
            assert state["result"]["semaphore_status"] == "success"
            log = await agent.call_tool("angel_output", {"request_id": state["id"]})
            assert not log.is_error, log.structured_content
            assert "ok: [web1.example.org]" in log.structured_content["text"]
    (posted,) = fake.posted
    assert posted["template_id"] == 42


@synchronous
async def test_t_e2e_1_merge(data, write, run_dir, state_dir, served: Served) -> None:
    data["server"]["agent_socket"] = str(run_dir / "agent.sock")
    data["server"]["human_socket"] = str(run_dir / "human.sock")
    data["svn"]["binary"] = SVN
    data["repositories"] = [{"name": "playbooks", "url": served.url, "trunk": "trunk"}]
    config_file = write(with_keys(data, {"alice": [ALICE]}))
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "un\ndeux\n"))
    mcp_file = mcp_config(run_dir / "mcp.toml", run_dir / "agent.sock")
    with (
        service(config_file, state_dir, real_svn=True) as fake,
        running(mcp_file, 55, fake_service=False) as mcp,
    ):
        async with mcp.client("agent-a") as agent:
            deposited = await agent.call_tool(
                "svn_merge",
                {
                    "task": "1400",
                    "reason": "Fusionner la correction du vhost",
                    "message": "web: corrige le modèle de vhost",
                    "merges": [{"repo": "playbooks", "revision": revision}],
                },
            )
            state = deposited.structured_content
            assert not deposited.is_error, state
            assert state["status"] == "pending"
            with human(run_dir / "human.sock") as browser:
                assert await asyncio.to_thread(
                    login_and_sign, browser, state["id"]
                ) == {"status": "approved"}
            state = await finished(agent, state)
            assert state["status"] == "done", state
            (commit,) = state["result"]["commits"]
            assert commit["status"] == "committed"
            log = await agent.call_tool("angel_output", {"request_id": state["id"]})
            assert log.is_error
            assert log.structured_content["error"]["code"] == "no_output"
    assert fake.calls == []
    message = served.svn("log", "-r", str(commit["revision"]), f"{served.local}/trunk")
    assert f"Angel-Request: {state['id']}" in message
    assert served.svn("cat", f"{served.local}/trunk/a.txt") == "un\ndeux\n"
