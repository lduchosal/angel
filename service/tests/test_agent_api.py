"""agent.sock (§10.1): deposit, list, state, cancel, output (R-REQ, R-API)."""

import threading
import time

import pytest
from agent_support import Api, serving

from angel_service.agent.deposit import read_deposit
from angel_service.state import Status
from angel_service.storage.records import Failure, NewRequest


@pytest.fixture
def two_agents(data, write):
    """The configuration, with agent-b next to agent-a."""
    data["agents"].append({"name": "agent-b", "branch_prefix": "branches/agent-b/"})
    return write(data)


@pytest.fixture
def api(two_agents, state_dir):
    with serving(two_agents, state_dir, deposit_wait=5, poll_interval=0.02) as served:
        yield served


def test_deposit_pending(api: Api) -> None:
    response = api.deposit()
    assert response.status_code == 201
    state = response.json()
    assert state["status"] == "pending"
    assert state["summary"].startswith("deploy-web")
    assert state["url"] == f"https://approve.example.org/requests/{state['id']}"
    assert (state["duplicate"], state["approved_by"], state["error"]) == (
        False,
        None,
        None,
    )
    assert state["expires_at"] == "2026-01-15T10:30:00Z"
    assert state["created_at"] == "2026-01-15T10:00:00Z"
    assert "reason" not in state
    assert "Vérifier" not in response.text


@pytest.mark.parametrize(
    ("changes", "code", "status"),
    [
        ({"agent": "agent-z"}, "unknown_agent", 403),
        ({"agent": ""}, "invalid_request", 400),
        ({"task": "14a"}, "invalid_request", 400),
        ({"task": "\u0661\u0664"}, "invalid_request", 400),
        ({"task": "12345678901"}, "invalid_request", 400),
        ({"reason": ""}, "invalid_request", 400),
        ({"reason": "x" * 2001}, "invalid_request", 400),
        ({"kind": "merge"}, "invalid_request", 400),
        ({"kind": "other"}, "invalid_request", 400),
        ({"merge": {}}, "invalid_request", 400),
        ({"payload": {}}, "invalid_request", 400),
        ({"run": {"template": "t", "playbook": "x.yml"}}, "invalid_request", 400),
        (
            {"run": {"template": "t", "extra_vars": {"ansible_host": "x"}}},
            "invalid_extra_vars",
            400,
        ),
    ],
)
def test_deposit_refused_before_recording(api: Api, changes, code, status) -> None:
    response = api.deposit(**changes)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    listed = api.client.get("/v1/requests", params={"agent": "agent-a"})
    assert listed.json() == {"requests": []}


@pytest.mark.parametrize(
    ("content", "headers", "code", "status"),
    [
        (b"{", {"content-type": "application/json"}, "invalid_request", 400),
        (b"[]", {"content-type": "application/json"}, "invalid_request", 400),
        (b"{}", {"content-type": "text/plain"}, "invalid_request", 400),
        (
            b" " * (64 * 1024 + 1),
            {"content-type": "application/json"},
            "body_too_large",
            413,
        ),
    ],
)
def test_deposit_body(api: Api, content, headers, code, status) -> None:
    response = api.client.post("/v1/requests", content=content, headers=headers)
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


def test_t_req_1_long_preparation_then_pending(config_file, state_dir) -> None:
    with serving(config_file, state_dir, deposit_wait=0.1, poll_interval=0.02) as api:
        api.svn.gate.clear()
        response = api.deposit()
        assert response.status_code == 202
        state = response.json()
        assert (state["status"], state["summary"], state["expires_at"]) == (
            "preparing",
            "run en préparation",
            None,
        )
        threading.Timer(0.1, api.svn.gate.set).start()
        later = api.state(state["id"], wait=5).json()
        assert later["status"] == "pending"


def test_t_req_1_preparation_refused(api: Api) -> None:
    response = api.deposit(run={"template": "absent"})
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "template_not_found",
            "message": "aucun template de ce nom",
            "details": {},
        }
    }
    (refused,) = api.client.get("/v1/requests", params={"agent": "agent-a"}).json()[
        "requests"
    ]
    assert refused["status"] == "refused"
    assert refused["error"]["code"] == "template_not_found"


def test_t_req_1_refusal_details_kept(api: Api) -> None:
    api.fake.templates[42]["task_params"]["allow_override_limit"] = False
    response = api.deposit()
    assert response.status_code == 409
    assert response.json()["error"]["details"] == {"field": "limit"}


def test_t_req_1_preparation_too_long(config_file, state_dir) -> None:
    options = {"deposit_wait": 5, "poll_interval": 0.02, "timeout": 0.1}
    with serving(config_file, state_dir, **options) as api:
        api.svn.gate.clear()
        response = api.deposit()
        assert response.status_code == 202
        state = response.json()
        assert state["status"] == "refused"
        assert state["error"] == {
            "code": "prepare_timeout",
            "message": "préparation de plus de 0 s",
            "details": {"seconds": 0},
        }


def test_t_req_2_same_deposit_while_preparing(config_file, state_dir) -> None:
    with serving(config_file, state_dir, deposit_wait=0.05, poll_interval=0.02) as api:
        api.svn.gate.clear()
        first = api.deposit().json()
        second = api.deposit(reason="autre raison")
        assert second.status_code == 200
        assert (second.json()["id"], second.json()["duplicate"]) == (first["id"], True)
        other = api.deposit(task="1401").json()
        assert other["id"] != first["id"]
        api.svn.gate.set()
        assert api.state(first["id"], wait=5).json()["status"] == "pending"


def test_r_req_3_same_payload_already_pending(api: Api) -> None:
    first = api.deposit().json()
    again = api.deposit(reason="encore")
    assert again.status_code == 200
    assert (again.json()["id"], again.json()["duplicate"]) == (first["id"], True)
    assert again.json()["status"] == "pending"
    requests = api.client.get("/v1/requests", params={"agent": "agent-a"}).json()
    refused = [r for r in requests["requests"] if r["status"] == "refused"]
    assert refused[0]["error"] == {
        "code": "duplicate_pending",
        "message": "une demande identique attend déjà la signature",
        "details": {"existing": first["id"]},
    }


def test_r_req_4_too_many_pending(config_file, state_dir, data, write) -> None:
    data["approval"]["max_pending_per_agent"] = 1
    with serving(write(data), state_dir, deposit_wait=5) as api:
        assert api.deposit().status_code == 201
        response = api.deposit(task="1401")
        assert (response.status_code, response.json()["error"]["code"]) == (
            429,
            "too_many_pending",
        )


def test_unexpected_error_does_not_leave_preparing(api: Api) -> None:
    api.svn.error = RuntimeError("bogue")
    response = api.deposit()
    assert response.status_code == 202
    assert response.json()["status"] == "refused"
    assert response.json()["error"]["code"] == "interrupted"


def test_t_req_3_stop_refuses_with_interrupted(config_file, state_dir) -> None:
    with serving(config_file, state_dir, deposit_wait=0.05) as api:
        api.svn.gate.clear()
        request_id = api.deposit().json()["id"]
        api.client.portal.call(api.side.preparations.stop)
        state = api.state(request_id).json()
        assert (state["status"], state["error"]["code"]) == ("refused", "interrupted")
        assert api.side.preparations.running(request_id) is None


def test_t_api_2_other_agent_sees_nothing(api: Api) -> None:
    """R-API-1: the request of another agent answers 404, as one that does not exist."""
    request_id = api.deposit().json()["id"]
    response = api.state(request_id, agent="agent-b")
    assert (response.status_code, response.json()["error"]["code"]) == (
        404,
        "not_found",
    )
    assert api.state("absent", agent="agent-b").json() == response.json()
    cancel = api.client.post(
        f"/v1/requests/{request_id}/cancel", json={"agent": "agent-b"}
    )
    assert cancel.status_code == 404
    output = api.client.get(
        f"/v1/requests/{request_id}/output", params={"agent": "agent-b"}
    )
    assert output.status_code == 404
    listed = api.client.get("/v1/requests", params={"agent": "agent-b"}).json()
    assert listed == {"requests": []}
    assert api.state(request_id).json()["status"] == "pending"


@pytest.mark.parametrize(
    "params",
    [{}, {"agent": ""}, {"agent": "agent-z"}],
)
def test_agent_required_in_query(api: Api, params) -> None:
    response = api.client.get("/v1/requests", params=params)
    assert response.json()["error"]["code"] in {"invalid_request", "unknown_agent"}
    assert response.status_code in {400, 403}


def _record(api: Api, task: str, end: Status | None = None) -> str:
    """A request recorded directly, left preparing or moved to ``end``."""
    store = api.side.store
    new = NewRequest("run", "agent-a", task, "r", {"task": task})
    request_id = api.db(store.create, new, api.clock()).request.id
    if end is not None:
        api.db(
            store.transition,
            request_id,
            Status.PREPARING,
            end,
            api.clock(),
            Failure("x"),
        )
    api.clock.advance(1)
    return request_id


def test_r_api_4_list_order_and_limit(api: Api) -> None:
    finished = [_record(api, str(n), Status.REFUSED) for n in range(55)]
    open_ones = [_record(api, f"9{n}") for n in range(2)]
    ids = [
        r["id"]
        for r in api.client.get("/v1/requests", params={"agent": "agent-a"}).json()[
            "requests"
        ]
    ]
    assert ids == open_ones[::-1] + finished[::-1][:50]


@pytest.mark.parametrize("wait", ["51", "-1", "x", "1.5", "\uff11"])
def test_state_wait_bounds(api: Api, wait: str) -> None:
    request_id = api.deposit().json()["id"]
    response = api.state(request_id, wait=wait)
    assert (response.status_code, response.json()["error"]["code"]) == (
        400,
        "invalid_request",
    )


def test_state_wait_returns_on_change(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    cancel = threading.Timer(
        0.2,
        lambda: api.client.post(
            f"/v1/requests/{request_id}/cancel", json={"agent": "agent-a"}
        ),
    )
    cancel.start()
    started = time.monotonic()
    state = api.state(request_id, wait=10).json()
    assert state["status"] == "cancelled"
    assert time.monotonic() - started < 5
    cancel.join()


def test_state_wait_ends_without_change(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    started = time.monotonic()
    assert api.state(request_id, wait=1).json()["status"] == "pending"
    assert time.monotonic() - started >= 1


def test_state_final_returns_at_once(api: Api) -> None:
    request_id = _record(api, "1", Status.REFUSED)
    started = time.monotonic()
    assert api.state(request_id, wait=50).json()["status"] == "refused"
    assert time.monotonic() - started < 5


def test_r_sta_3_expired_when_read(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    api.clock.advance(1800)
    assert api.state(request_id).json()["status"] == "expired"
    cancel = api.client.post(
        f"/v1/requests/{request_id}/cancel", json={"agent": "agent-a"}
    )
    assert (cancel.status_code, cancel.json()["error"]["code"]) == (409, "not_pending")


def test_cancel_pending(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    url = f"/v1/requests/{request_id}/cancel"
    response = api.client.post(url, json={"agent": "agent-a"})
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")
    again = api.client.post(url, json={"agent": "agent-a"})
    assert (again.status_code, again.json()["error"]["code"]) == (409, "not_pending")


def test_cancel_preparing_stops_the_preparation(config_file, state_dir) -> None:
    with serving(config_file, state_dir, deposit_wait=0.05) as api:
        api.svn.gate.clear()
        request_id = api.deposit().json()["id"]
        url = f"/v1/requests/{request_id}/cancel"
        assert api.client.post(url, json={"agent": "agent-a"}).json()["status"] == (
            "cancelled"
        )
        deadline = time.monotonic() + 5
        while api.side.preparations.running(request_id) is not None:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        state = api.state(request_id).json()
        assert (state["status"], state["error"]) == ("cancelled", None)


def test_cancel_during_freeze_keeps_cancelled(config_file, state_dir) -> None:
    with serving(config_file, state_dir, deposit_wait=0.05) as api:
        api.svn.gate.clear()
        request_id = api.deposit().json()["id"]
        store = api.side.store
        api.db(
            store.transition,
            request_id,
            Status.PREPARING,
            Status.CANCELLED,
            api.clock(),
        )
        api.svn.gate.set()
        deadline = time.monotonic() + 5
        while api.side.preparations.running(request_id) is not None:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert api.state(request_id).json()["status"] == "cancelled"


@pytest.mark.parametrize(
    "body", [{}, {"agent": "agent-a", "reason": "x"}, {"agent": 1}]
)
def test_cancel_body(api: Api, body) -> None:
    request_id = api.deposit().json()["id"]
    response = api.client.post(f"/v1/requests/{request_id}/cancel", json=body)
    assert (response.status_code, response.json()["error"]["code"]) == (
        400,
        "invalid_request",
    )


def _output(api: Api, request_id: str, **params: object):
    params = {"agent": "agent-a", **params}
    return api.client.get(f"/v1/requests/{request_id}/output", params=params)


def test_t_api_4_output_of_a_run(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    assert _output(api, request_id).json() == {
        "text": "",
        "next_offset": 0,
        "complete": False,
    }
    assert _output(api, request_id, offset=7).json()["next_offset"] == 7
    api.clock.advance(1800)
    assert _output(api, request_id).json()["complete"] is True
    response = _output(api, request_id, offset="-1")
    assert response.status_code == 400


def test_t_api_4_output_of_a_merge(api: Api) -> None:
    new = NewRequest("merge", "agent-a", "1", "r", {"m": 1})
    request_id = api.db(api.side.store.create, new, api.clock()).request.id
    response = _output(api, request_id)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "no_output",
    )


def test_unknown_route_and_method(api: Api) -> None:
    assert api.client.get("/v1/absent").json()["error"]["code"] == "not_found"
    response = api.client.delete("/v1/requests")
    assert (response.status_code, response.json()["error"]["code"]) == (
        405,
        "invalid_request",
    )


def test_r_ops_3_health(api: Api) -> None:
    response = api.client.get("/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["database"], body["svn"]) == ("ok", "ok", "unknown")
    deadline = time.monotonic() + 5
    while api.side.probes["svn"].status == "unknown":
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert api.client.get("/v1/health").json()["svn"] == "ok"


def test_r_ops_3_health_database_unusable(api: Api) -> None:
    api.side.worker.connection.close()
    response = api.client.get("/v1/health")
    assert (response.status_code, response.json()["status"]) == (503, "error")
    assert response.json()["database"] == "error"


def test_duplicate_of_a_preparation_without_task(api: Api) -> None:
    """After a restart, a request may be preparing with nobody preparing it."""
    body = {
        "kind": "run",
        "agent": "agent-a",
        "task": "1400",
        "reason": "x",
        "run": {"template": "deploy-web", "limit": ["web1.example.org"]},
    }
    new, _entry = read_deposit(body, api.side.config)
    request_id = api.db(api.side.store.create, new, api.clock()).request.id
    response = api.deposit()
    assert response.status_code == 200
    assert (response.json()["id"], response.json()["status"]) == (
        request_id,
        "preparing",
    )
