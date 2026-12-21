"""T-E2E-1 in Chromium: an agent deposits through angel-mcp, a human logs in and signs
with a key in the browser, the request ends done.

The service runs as in production on its two sockets, behind a TLS front on
https://localhost.
Semaphore is a fake; the merge uses the real svn on svnserve.
"""

from pathlib import Path

from browser_support import (
    RUN,
    configure,
    deposit,
    final,
    front,
    log_in_and_sign,
    on_agent,
    until_ended,
)
from e2e_support import mcp_config, service
from mcp_support import running
from playwright.sync_api import Browser
from svn_support import SVN, Served, on_branch, put


def _signed(browser: Browser, url: str, origin: str) -> str:
    """Sign in a new browser context; the final status shown by the page."""
    context = browser.new_context()
    page = context.new_page()
    log_in_and_sign(context, page, url, origin)
    status = until_ended(page)
    context.close()
    return status


def test_t_e2e_1_run_in_chromium(browser: Browser, tls, data, run_dir: Path) -> None:
    with front(run_dir / "human.sock", tls) as origin:
        config = configure(data, origin, run_dir)
        mcp_file = mcp_config(run_dir / "mcp.toml", run_dir / "agent.sock")
        with (
            service(config, Path(data["server"]["state_dir"])) as fake,
            running(mcp_file, 55, fake_service=False) as mcp,
        ):
            fake.progress = ["running", "success"]
            fake.outputs[7712] = [{"output": "ok: [web1.example.org]"}]
            state = on_agent(deposit(mcp, "sema_run", RUN))
            assert state["url"] == f"{origin}/requests/{state['id']}"
            assert _signed(browser, state["url"], origin) == "done"
            ended = on_agent(final(mcp, state))
    assert ended["status"] == "done", ended
    assert ended["approved_by"] == "alice"
    (posted,) = fake.posted
    assert posted["template_id"] == 42


def test_t_e2e_1_merge_in_chromium(
    browser: Browser, tls, data, run_dir: Path, served: Served
) -> None:
    data["svn"]["binary"] = SVN
    data["repositories"] = [{"name": "playbooks", "url": served.url, "trunk": "trunk"}]
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "un\ndeux\n"))
    merge = {
        "task": "1400",
        "reason": "Fusionner la correction du vhost",
        "message": "web: corrige le modèle de vhost",
        "merges": [{"repo": "playbooks", "revision": revision}],
    }
    with front(run_dir / "human.sock", tls) as origin:
        config = configure(data, origin, run_dir)
        mcp_file = mcp_config(run_dir / "mcp.toml", run_dir / "agent.sock")
        with (
            service(config, Path(data["server"]["state_dir"]), real_svn=True),
            running(mcp_file, 55, fake_service=False) as mcp,
        ):
            state = on_agent(deposit(mcp, "svn_merge", merge))
            assert _signed(browser, state["url"], origin) == "done"
            ended = on_agent(final(mcp, state))
    (commit,) = ended["result"]["commits"]
    assert commit["status"] == "committed"
    assert served.svn("cat", f"{served.local}/trunk/a.txt") == "un\ndeux\n"
