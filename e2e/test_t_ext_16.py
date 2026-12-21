"""T-EXT-16: the extension in a real code-server, with Chromium.

The environment of T-E2E-1, plus code-server with the extension installed and set on
angel-mcp. A request deposited by the agent raises a notification; its button opens the
page of the request in a new tab, where the human signs. Back in the editor, the state
"terminée" appears without any action.
"""

import contextlib
from pathlib import Path

from browser_support import (
    RUN,
    configure,
    deposit,
    final,
    front,
    log_in_and_sign,
    on_agent,
)
from code_server_support import code_server, package
from e2e_support import mcp_config, service
from mcp_support import TOKENS, running
from playwright.sync_api import Browser, Page, expect

MINUTE = 60_000


async def _cancelled(mcp, task: str) -> dict:
    """A request of ``task`` deposited then cancelled by the agent; its state."""

    async with mcp.client("agent-a") as agent:
        deposited = await agent.call_tool("sema_run", RUN | {"task": task})
        request_id = deposited.structured_content["id"]
        cancelled = await agent.call_tool("angel_cancel", {"request_id": request_id})
    assert not cancelled.is_error, cancelled.structured_content
    return dict(cancelled.structured_content)


def _row(page: Page, text: str):
    return page.locator(".monaco-list-row", has_text=text)


def _opened_view(page: Page, editor: str) -> None:
    """Open the view « Demandes » of the extension, once it has listed the requests."""
    page.goto(editor)
    page.locator(".activitybar a.action-label[aria-label='angel']").click(
        timeout=MINUTE
    )
    expect(_row(page, "Aucune demande")).to_be_visible(timeout=MINUTE)


def test_t_ext_16_code_server(
    browser: Browser, tls, data, run_dir: Path, tmp_path
) -> None:
    vsix = package(tmp_path)
    token = run_dir / "token"
    token.write_text(TOKENS["agent-a"] + "\n", encoding="utf-8")
    token.chmod(0o600)
    with front(run_dir / "human.sock", tls) as origin:
        config = configure(data, origin, run_dir)
        mcp_file = mcp_config(run_dir / "mcp.toml", run_dir / "agent.sock")
        with contextlib.ExitStack() as stack:
            fake = stack.enter_context(
                service(config, Path(data["server"]["state_dir"]))
            )
            mcp = stack.enter_context(running(mcp_file, 55, fake_service=False))
            settings = {
                "angel.url": mcp.url,
                "angel.tokenFile": str(token),
                "angel.approveOrigin": origin,
                "angel.refreshSeconds": 5,
                "workbench.startupEditor": "none",
                "telemetry.telemetryLevel": "off",
            }
            editor = stack.enter_context(
                code_server(run_dir / "cs", vsix, settings, origin)
            )
            fake.progress = ["running", "success"]
            context = browser.new_context()
            page = context.new_page()
            _opened_view(page, editor)

            # Le groupe « Terminées », fermé par défaut, est ouvert avant la
            # signature : ensuite, plus aucun clic dans l'éditeur.
            on_agent(_cancelled(mcp, "1401"))
            _row(page, "Terminées").click(timeout=MINUTE)
            expect(_row(page, "annulée")).to_be_visible(timeout=MINUTE)

            state = on_agent(deposit(mcp, "sema_run", RUN))
            toast = page.locator(
                ".notification-toast", has_text="Demande à signer, tâche #1400"
            )
            with context.expect_page(timeout=MINUTE) as opened:
                toast.get_by_role("button", name="Ouvrir").click(timeout=MINUTE)
            tab = opened.value
            tab.wait_for_load_state()
            assert tab.url.startswith(origin)
            log_in_and_sign(context, tab, state["url"], origin)

            done = _row(page, "#1400").filter(has_text="terminée")
            expect(done).to_be_visible(timeout=MINUTE)
            ended = on_agent(final(mcp, state))
            context.close()
    assert ended["status"] == "done", ended
