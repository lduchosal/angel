"""The guard and the routes of §6.

T-MCP-1 (R-MCP-8, R-MCP-9, R-MCP-11, R-MCP-31), T-MCP-2 (R-MCP-10), T-MCP-6 (R-MCP-18,
R-MCP-20), T-MCP-9, T-MCP-10 (R-MCP-23), T-MCP-13 (R-MCP-12, R-MCP-29), T-MCP-14,
R-MCP-17, R-MCP-19, R-MCP-22, R-MCP-27.
"""

import concurrent.futures
import json

import pytest
from fake_service import OUTPUT, REQUEST_ID, STATE
from mcp_support import TOKENS

from angel_service.codes import HTTP_STATUS

STATE_PATH = f"/client/v1/requests/{REQUEST_ID}"
MCP_CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


def _paths() -> list[tuple[str, str]]:
    return [
        ("POST", "/mcp"),
        ("GET", "/client/v1/whoami"),
        ("GET", "/client/v1/requests"),
        ("GET", STATE_PATH),
        ("GET", f"{STATE_PATH}/output"),
        ("POST", f"{STATE_PATH}/cancel"),
    ]


@pytest.mark.parametrize(("method", "path"), _paths())
@pytest.mark.parametrize(
    "refusal",
    [
        (None, {}, 401),
        (None, {"Authorization": "Bearer inconnu"}, 401),
        (None, {"Authorization": f"Basic {TOKENS['agent-a']}"}, 401),
        (None, {"Authorization": TOKENS["agent-a"]}, 401),
        ("agent-a", {"Host": "approve.example.org"}, 403),
        ("agent-a", {"Host": "localhost:8750"}, 403),
        ("agent-a", {"Origin": "http://127.0.0.1"}, 403),
        ("agent-a", {"Origin": "null"}, 403),
    ],
)
def test_t_mcp_1_refused_before_anything(mcp, method, path, refusal) -> None:
    agent, headers, status = refusal
    with mcp.http(agent, **headers) as http:
        response = http.request(method, path, json=MCP_CALL)
    assert response.status_code == status
    assert response.json()["error"]["code"] == (
        "not_authenticated" if status == 401 else "origin_invalid"
    )
    assert mcp.fake.received == []
    (line,) = [json.loads(item) for item in mcp.journal.getvalue().splitlines()]
    assert (line["event"], line["level"], line["route"]) == (
        "auth.refused",
        "warning",
        path,
    )


def test_t_mcp_14_whoami(mcp) -> None:
    for agent in TOKENS:
        with mcp.http(agent) as http:
            assert http.get("/client/v1/whoami").json() == {"agent": agent}
    assert mcp.fake.received == []


def test_r_mcp_17_routes_relayed(mcp) -> None:
    with mcp.http("agent-b") as http:
        assert http.get("/client/v1/requests").json() == {"requests": [STATE]}
        assert http.get(STATE_PATH).json() == STATE
        assert (
            http.get(f"{STATE_PATH}/output", params={"offset": "012"}).json() == OUTPUT
        )
        assert http.get(f"{STATE_PATH}/output").status_code == 200
        cancelled = http.post(f"{STATE_PATH}/cancel")
        assert cancelled.json()["status"] == "cancelled"
        assert http.post(f"{STATE_PATH}/cancel", json={}).status_code == 200
    listing, state, output, default, cancel, again = mcp.fake.received
    assert (listing.path, listing.query) == ("/v1/requests", [("agent", "agent-b")])
    assert (state.path, state.query) == (
        f"/v1/requests/{REQUEST_ID}",
        [("agent", "agent-b")],
    )
    assert output.query == [("agent", "agent-b"), ("offset", "12")]
    assert default.query == [("agent", "agent-b"), ("offset", "0")]
    assert (cancel.path, cancel.body) == (
        f"/v1/requests/{REQUEST_ID}/cancel",
        {"agent": "agent-b"},
    )
    assert again.body == {"agent": "agent-b"}


def test_r_mcp_12_token_never_sent(mcp) -> None:
    with mcp.http() as http:
        http.get(STATE_PATH)
    (state,) = mcp.fake.received
    assert "authorization" not in state.headers
    assert TOKENS["agent-a"] not in json.dumps(state.headers)


@pytest.mark.parametrize(
    ("method", "path", "params", "body"),
    [
        ("GET", "/client/v1/whoami", {"agent": "agent-b"}, None),
        ("GET", "/client/v1/requests", {"agent": "agent-b"}, None),
        ("GET", STATE_PATH, {"agent": "agent-b"}, None),
        ("GET", f"{STATE_PATH}/output", {"agent": "agent-b"}, None),
        ("POST", f"{STATE_PATH}/cancel", {"agent": "agent-b"}, None),
        ("POST", f"{STATE_PATH}/cancel", {}, {"agent": "agent-b"}),
    ],
)
def test_t_mcp_2_agent_in_a_route(mcp, method, path, params, body) -> None:
    with mcp.http() as http:
        response = http.request(method, path, params=params, json=body)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert "jeton" in error["message"]
    assert mcp.fake.received == []


@pytest.mark.parametrize(
    ("method", "path", "params", "content"),
    [
        ("GET", "/client/v1/requests", {"x": "1"}, None),
        ("GET", STATE_PATH, {"wait": "5"}, None),
        ("GET", f"{STATE_PATH}/output", {"offset": "-1"}, None),
        ("GET", f"{STATE_PATH}/output", {"offset": "1.5"}, None),
        ("GET", f"{STATE_PATH}/output", {"offset": "\uff11"}, None),
        ("GET", f"{STATE_PATH}/output", {"offset": "1" * 19}, None),
        ("GET", f"{STATE_PATH}/output?offset=1&offset=2", None, None),
        ("POST", f"{STATE_PATH}/cancel", None, b"[]"),
        ("POST", f"{STATE_PATH}/cancel", None, b"{"),
        ("POST", f"{STATE_PATH}/cancel", None, b'{"reason": "x"}'),
    ],
)
def test_r_mcp_19_parameters_checked(mcp, method, path, params, content) -> None:
    with mcp.http() as http:
        response = http.request(method, path, params=params, content=content)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"
    assert mcp.fake.received == []


@pytest.mark.parametrize(
    "raw",
    [
        "/client/v1/requests/..%2f..%2fv1%2fhealth",
        "/client/v1/requests/%2e%2e",
        f"/client/v1/requests/{REQUEST_ID}%3Fagent=agent-b",
        f"/client/v1/requests/{REQUEST_ID}%0A",
        f"/client/v1/requests/{REQUEST_ID.upper()}",
        "/client/v1/requests/x/output",
    ],
)
def test_t_mcp_9_identifiers_refused(mcp, raw: str) -> None:
    with mcp.http() as http:
        response = http.get(raw)
    assert response.status_code in {400, 404}
    assert mcp.fake.received == []


@pytest.mark.parametrize("code", sorted(HTTP_STATUS))
def test_t_mcp_6_every_code_kept(mcp, code: str) -> None:
    error = {"error": {"code": code, "message": f"message {code}", "details": {"n": 1}}}
    for name in ("listing", "state", "output", "cancel"):
        mcp.fake.answers[name] = (HTTP_STATUS[code], error)
    with mcp.http() as http:
        for response in (
            http.get("/client/v1/requests"),
            http.get(STATE_PATH),
            http.get(f"{STATE_PATH}/output"),
            http.post(f"{STATE_PATH}/cancel"),
        ):
            assert (response.status_code, response.json()) == (HTTP_STATUS[code], error)


def test_t_mcp_7_route_without_service(alone) -> None:
    mcp = alone
    mcp.socket.unlink()
    with mcp.http() as http:
        response = http.get(STATE_PATH)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "service_unavailable"
        with mcp.restarted():
            assert http.get(STATE_PATH).status_code == 200


def test_r_mcp_22_body_too_large(mcp) -> None:
    with mcp.http() as http:
        response = http.post(f"{STATE_PATH}/cancel", content=b" " * (64 * 1024 + 1))
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "body_too_large"
        assert (
            http.post(f"{STATE_PATH}/cancel", content=b" " * (64 * 1024)).status_code
            == 200
        )
    assert len(mcp.fake.received) == 1


def test_t_mcp_10_eleventh_refused_other_agent_served(mcp) -> None:
    mcp.fake.hold.clear()
    mcp.fake.held.add("state")
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:

        def read(agent: str) -> int:
            with mcp.http(agent) as http:
                return http.get(STATE_PATH).status_code

        held = [pool.submit(read, "agent-a") for _ in range(10)]
        while len(mcp.fake.received) < 10:
            pass
        with mcp.http("agent-a") as http:
            eleventh = http.get(STATE_PATH)
        assert eleventh.status_code == 429
        assert eleventh.json()["error"]["code"] == "too_many_attempts"
        mcp.fake.held.clear()
        with mcp.http("agent-b") as http:
            assert http.get(STATE_PATH).status_code == 200
        mcp.fake.hold.set()
        assert [future.result() for future in held] == [200] * 10
    with mcp.http("agent-a") as http:
        assert http.get(STATE_PATH).status_code == 200


def test_r_mcp_27_health(alone) -> None:
    mcp = alone
    with mcp.http(None) as http:
        response = http.get("/health")
        assert (response.status_code, response.json()) == (200, {"status": "ok"})
        mcp.fake.answers["health"] = (503, {"status": "error", "database": "error"})
        response = http.get("/health")
        assert (response.status_code, response.json()) == (
            503,
            {"status": "service_unavailable"},
        )
        mcp.socket.unlink()
        assert http.get("/health").json() == {"status": "service_unavailable"}
    with mcp.http(None, Origin="http://127.0.0.1") as http:
        assert http.get("/health").status_code == 403
    with mcp.http(None, Host="approve.example.org") as http:
        assert http.get("/health").status_code == 403


def test_t_mcp_13_no_token_nor_reason_written(mcp) -> None:
    reason = "motif-secret-de-test"
    with mcp.http() as http:
        http.get(STATE_PATH)
        http.post(f"{STATE_PATH}/cancel", json={"reason": reason})
    with mcp.http(None, Authorization=f"Bearer {TOKENS['agent-b']}x") as http:
        refused = http.get(STATE_PATH)
    written = mcp.journal.getvalue() + refused.text
    for secret in (*TOKENS.values(), reason):
        assert secret not in written
    assert "token_sha256" not in written
