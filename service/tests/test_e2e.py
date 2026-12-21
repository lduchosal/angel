"""T-E2E-1 for a run and a merge: an agent deposits through angel-mcp, a human signs on
human.sock, the request ends done.

The service is wired as in production (agent_side, both apps on their Unix sockets).
Semaphore is a fake; svn is a fake for the run, the real one on svnserve for the merge.
"""

import asyncio
import re
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from e2e_support import ORIGIN, finished, human, mcp_config, service
from mcp_support import running, synchronous
from service_support import Authenticator, credential_json, with_keys
from svn_support import SVN, Served, on_branch, put

from angel_service.signature.assertion import b64url_decode

ALICE = Authenticator()


@pytest.fixture
def run_dir() -> Iterator[Path]:
    """A short private folder: a socket path holds about 100 bytes at most."""
    path = Path(tempfile.mkdtemp(prefix="angel-e2e-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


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
