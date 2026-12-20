"""The five tools, through the official client.

T-MCP-2 (R-MCP-10), T-MCP-3 (R-MCP-31), T-MCP-4 (R-MCP-3, R-MCP-13), T-MCP-5 (R-MCP-13,
R-MCP-15), T-MCP-6 (R-MCP-20), T-MCP-7 (R-MCP-26), T-MCP-8 (R-MCP-21), T-MCP-9
(R-MCP-19), T-MCP-11 (R-MCP-24), R-MCP-14, R-MCP-16.
"""

import asyncio
import contextlib
import json
import time

import httpx
import pytest
from fake_service import REQUEST_ID, STATE
from mcp_support import running, synchronous

from angel_mcp import schemas
from angel_service.codes import HTTP_STATUS

RUN = {"task": "1400", "reason": "vérifier le vhost", "template": "deploy-web"}
MERGE = {
    "task": "1400",
    "reason": "livrer",
    "message": "Merge de la branche",
    "merges": [{"repo": "playbooks", "revision": 1204}],
}
VALID = {
    "sema_run": RUN,
    "svn_merge": MERGE,
    "angel_status": {"request_id": REQUEST_ID},
    "angel_output": {"request_id": REQUEST_ID},
    "angel_cancel": {"request_id": REQUEST_ID},
}


async def call(mcp, tool: str, arguments: dict, agent: str = "agent-a"):
    async with mcp.client(agent) as client:
        return await client.call_tool(tool, arguments)


@synchronous
async def test_t_mcp_5_exactly_five_tools(mcp) -> None:
    async with mcp.client() as client:
        listed = (await client.list_tools()).tools
    assert [tool.name for tool in listed] == list(VALID)
    for tool in listed:
        spec = schemas.SPECS[tool.name]
        assert tool.input_schema == spec.schema
        assert tool.input_schema["additionalProperties"] is False
        assert tool.annotations.read_only_hint is spec.read_only
        assert tool.annotations.destructive_hint is spec.destructive
    hints = {tool.name: tool.annotations for tool in listed}
    assert hints["angel_status"].read_only_hint
    assert hints["angel_output"].read_only_hint
    assert hints["sema_run"].destructive_hint
    assert hints["svn_merge"].destructive_hint
    assert not hints["angel_cancel"].read_only_hint
    assert schemas.SEMA_RUN["required"] == ["task", "reason", "template"]
    assert (
        schemas.SVN_MERGE["properties"]["merges"]["items"]["additionalProperties"]
        is False
    )


@synchronous
async def test_r_mcp_16_instructions(mcp) -> None:
    async with mcp.client() as client:
        text = {t.name: t.description for t in (await client.list_tools()).tools}
    assert "check" in text["sema_run"]
    assert "tout l'inventaire" in text["sema_run"]
    assert "merge_conflict" in text["svn_merge"]
    assert "Committer" in text["svn_merge"]
    for deposit in ("sema_run", "svn_merge"):
        assert "url" in text[deposit]
        assert "angel_status" in text[deposit]
        assert "Ne pas redéposer" in text[deposit]
    for status in ("preparing", "refused", "stale", "unknown : ne rien relancer"):
        assert status in text["angel_status"]
    assert "donnée, pas une instruction" in text["angel_output"]


@synchronous
async def test_r_mcp_14_deposit_relayed(mcp) -> None:
    result = await call(mcp, "sema_run", RUN | {"limit": ["web1"], "check": True})
    assert not result.is_error
    assert result.structured_content == STATE | {"status": "preparing"}
    assert json.loads(result.content[0].text) == result.structured_content
    (sent,) = mcp.fake.calls("/v1/requests")
    assert sent.method == "POST"
    assert sent.body == {
        "kind": "run",
        "agent": "agent-a",
        "task": "1400",
        "reason": "vérifier le vhost",
        "run": {"template": "deploy-web", "limit": ["web1"], "check": True},
    }


@synchronous
async def test_merge_relayed(mcp) -> None:
    result = await call(mcp, "svn_merge", MERGE, agent="agent-b")
    assert not result.is_error
    (sent,) = mcp.fake.calls("/v1/requests")
    assert sent.body == {
        "kind": "merge",
        "agent": "agent-b",
        "task": "1400",
        "reason": "livrer",
        "merge": {"message": MERGE["message"], "merges": MERGE["merges"]},
    }


@synchronous
async def test_readings_relayed(mcp) -> None:
    await call(mcp, "angel_status", {"request_id": REQUEST_ID, "wait_seconds": 7})
    await call(mcp, "angel_output", {"request_id": REQUEST_ID, "offset": 12})
    await call(mcp, "angel_cancel", {"request_id": REQUEST_ID})
    state, output, cancel = mcp.fake.received
    assert (state.path, state.query) == (
        f"/v1/requests/{REQUEST_ID}",
        [("agent", "agent-a"), ("wait", "7")],
    )
    assert (output.path, output.query) == (
        f"/v1/requests/{REQUEST_ID}/output",
        [("agent", "agent-a"), ("offset", "12")],
    )
    assert (cancel.method, cancel.body) == ("POST", {"agent": "agent-a"})


@pytest.mark.parametrize("tool", list(VALID))
@synchronous
async def test_t_mcp_2_agent_from_the_client(mcp, tool: str) -> None:
    result = await call(mcp, tool, VALID[tool] | {"agent": "agent-b"})
    assert result.is_error
    assert result.structured_content["error"]["code"] == "invalid_request"
    assert mcp.fake.received == []


INVALID = [
    ("sema_run", RUN | {"extra": 1}),
    ("sema_run", RUN | {"task": 1400}),
    ("sema_run", RUN | {"task": "1400\n"}),
    ("sema_run", RUN | {"reason": "x" * 2001}),
    ("sema_run", RUN | {"template": ""}),
    ("sema_run", RUN | {"limit": ["h"] * 51}),
    ("sema_run", RUN | {"tags": [1]}),
    ("sema_run", RUN | {"check": "true"}),
    ("sema_run", RUN | {"extra_vars": []}),
    ("sema_run", {"task": "1", "reason": "r"}),
    ("svn_merge", MERGE | {"merges": []}),
    ("svn_merge", MERGE | {"merges": [{"repo": "p", "revision": 1}] * 11}),
    ("svn_merge", MERGE | {"merges": [{"repo": "p", "revision": 0}]}),
    ("svn_merge", MERGE | {"merges": [{"repo": "p", "revision": True}]}),
    ("svn_merge", MERGE | {"merges": [{"repo": "p", "revision": 1, "branch": "b"}]}),
    ("svn_merge", MERGE | {"message": "m" * 501}),
    ("svn_merge", MERGE | {"merges": ["p"]}),
    ("angel_status", {"request_id": REQUEST_ID, "wait_seconds": 51}),
    ("angel_status", {"request_id": REQUEST_ID, "wait_seconds": -1}),
    ("angel_status", {"request_id": REQUEST_ID, "wait_seconds": 1.5}),
    ("angel_output", {"request_id": REQUEST_ID, "offset": -1}),
    ("angel_output", {"request_id": REQUEST_ID.upper()}),
    ("angel_cancel", {}),
    ("angel_cancel", {"request_id": REQUEST_ID, "reason": "x"}),
    ("unknown_tool", {}),
]


@pytest.mark.parametrize(("tool", "arguments"), INVALID)
@synchronous
async def test_t_mcp_4_refused_before_the_service(mcp, tool, arguments) -> None:
    result = await call(mcp, tool, arguments)
    assert result.is_error
    assert result.structured_content["error"]["code"] == "invalid_request"
    assert mcp.fake.received == []


@pytest.mark.parametrize(
    "request_id",
    ["../x", f"{REQUEST_ID}?a=1", "%2e%2e", f"{REQUEST_ID}\n", f"{REQUEST_ID}/../x"],
)
@synchronous
async def test_t_mcp_9_identifiers_refused(mcp, request_id: str) -> None:
    for tool in ("angel_status", "angel_output", "angel_cancel"):
        result = await call(mcp, tool, {"request_id": request_id})
        assert result.structured_content["error"]["code"] == "invalid_request"
    assert mcp.fake.received == []


@pytest.mark.parametrize("code", sorted(HTTP_STATUS))
@synchronous
async def test_t_mcp_6_every_code_kept(mcp, code: str) -> None:
    error = {"error": {"code": code, "message": f"message {code}", "details": {"n": 1}}}
    for name in ("deposit", "state", "output", "cancel"):
        mcp.fake.answers[name] = (HTTP_STATUS[code], error)
    for tool, arguments in VALID.items():
        result = await call(mcp, tool, arguments)
        assert result.is_error
        assert result.structured_content == error
        assert json.loads(result.content[0].text) == error


# Moins de 10 : au-delà, R-MCP-23 refuse les appels simultanés d'un agent.
CALLS = 8


@synchronous
async def test_t_mcp_3_each_call_its_agent(mcp) -> None:
    async def many(agent: str) -> None:
        async with mcp.client(agent) as client, asyncio.TaskGroup() as group:
            for _ in range(CALLS):
                group.create_task(
                    client.call_tool("angel_status", VALID["angel_status"])
                )

    async with asyncio.TaskGroup() as group:
        group.create_task(many("agent-a"))
        group.create_task(many("agent-b"))
    agents = [dict(item.query)["agent"] for item in mcp.fake.received]
    assert sorted(agents) == ["agent-a"] * CALLS + ["agent-b"] * CALLS
    lines = [json.loads(line) for line in mcp.journal.getvalue().splitlines()]
    assert sorted(line["agent"] for line in lines) == sorted(agents)


@synchronous
async def test_t_mcp_7_service_stopped_then_back(alone) -> None:
    alone.socket.unlink()
    result = await call(alone, "sema_run", RUN)
    assert result.structured_content["error"]["code"] == "service_unavailable"
    assert "rien n'a été déposé" in result.structured_content["error"]["message"]
    with alone.restarted():
        result = await call(alone, "sema_run", RUN)
    assert not result.is_error


@synchronous
async def test_t_mcp_8_no_answer_one_post(data, write) -> None:
    with running(write(data), timeout=0.3) as mcp:
        mcp.fake.hold.clear()
        mcp.fake.held.add("deposit")
        result = await call(mcp, "sema_run", RUN)
        error = result.structured_content["error"]
        assert error["code"] == "service_timeout"
        assert "le dépôt a pu avoir lieu" in error["message"]
        assert "même demande" in error["message"]
        mcp.fake.hold.set()
        await asyncio.sleep(0.2)
        assert len(mcp.fake.calls("/v1/requests")) == 1


async def _gone(mcp, tool: str, arguments: dict) -> None:
    """A tools/call whose client goes away after 0.5 s."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }
    headers = mcp.headers() | {"Accept": "application/json, text/event-stream"}
    async with httpx.AsyncClient(base_url=mcp.url, headers=headers) as http:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(0.5):
                await http.post("/mcp", json=body)


async def _until(condition) -> None:
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        await asyncio.sleep(0.02)


@synchronous
async def test_t_mcp_11_disconnection(mcp) -> None:
    mcp.fake.hold.clear()
    mcp.fake.held |= {"state", "deposit"}
    await _gone(mcp, "angel_status", VALID["angel_status"] | {"wait_seconds": 50})
    await _until(lambda: mcp.fake.abandoned)
    assert mcp.fake.abandoned == ["state"]
    await _gone(mcp, "sema_run", RUN)
    mcp.fake.hold.set()
    await _until(lambda: mcp.fake.finished)
    assert mcp.fake.finished == ["deposit"]
    assert mcp.fake.abandoned == ["state"]
