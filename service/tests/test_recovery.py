"""Recovery at start (§8): R-REC-1, R-REC-2, T-REC-1 for runs, T-REQ-3.

A SIGKILL leaves the database as the last committed transaction wrote it. Each test
builds the state left by a kill at one step of §6.3, then recovers: the task is never
sent twice.
"""

import json

import pytest
from agent_support import Api, approve_in_sql, serving

from angel_service.run.recovery import recover
from angel_service.run.task import task_body
from angel_service.signature.canonical import load_canonical
from angel_service.state import Status
from angel_service.storage.records import NewRequest
from angel_service.storage.runs import record_task, write_result


@pytest.fixture
def api(config_file, state_dir):
    with serving(config_file, state_dir, deposit_wait=5, poll_interval=0.01) as served:
        yield served


def _approved(api: Api) -> str:
    """A run signed at START, not yet executed."""
    request_id = api.deposit().json()["id"]
    api.db(approve_in_sql, api.side.worker.connection, request_id)
    return request_id


def _running(api: Api) -> str:
    """Killed after the move to running, before the POST."""
    request_id = _approved(api)
    api.db(
        api.side.store.transition,
        request_id,
        Status.APPROVED,
        Status.RUNNING,
        api.clock(),
    )
    return request_id


def _sent(api: Api, request_id: str) -> int:
    """The POST reached Semaphore: the task exists there."""
    request = api.db(api.side.store.get, request_id)
    body = task_body(request_id, load_canonical(request.payload))
    return api.fake.create_task(body)["id"]


def _recover(api: Api) -> int:
    return api.client.portal.call(recover, api.side.runs)


def _actions(api: Api) -> list[dict]:
    lines = [json.loads(line) for line in api.journal.getvalue().splitlines()]
    return [line["details"] for line in lines if line["event"] == "recovery.action"]


def test_t_rec_1_killed_after_signature(api: Api) -> None:
    request_id = _approved(api)
    assert _recover(api) == 1
    state = api.wait_run(request_id)
    assert state["status"] == "done"
    assert len(api.fake.posted) == 1
    assert _actions(api) == [{"from": "approved", "action": "resumed"}]


def test_r_rec_1_signed_too_long_ago(api: Api) -> None:
    request_id = _approved(api)
    api.clock.advance(301)
    _recover(api)
    state = api.state(request_id).json()
    assert (state["status"], state["error"]["code"]) == ("failed", "interrupted")
    assert api.fake.posted == []


def test_r_rec_1_signed_300_s_ago_resumed(api: Api) -> None:
    request_id = _approved(api)
    api.clock.advance(300)
    _recover(api)
    assert api.wait_run(request_id)["status"] == "done"


def test_t_rec_1_killed_before_the_post(api: Api) -> None:
    request_id = _running(api)
    _recover(api)
    state = api.wait_run(request_id)
    assert (state["status"], state["error"]["code"]) == (
        "unknown",
        "dispatch_unconfirmed",
    )
    assert api.fake.posted == []


def test_t_rec_1_killed_after_the_post(api: Api) -> None:
    request_id = _running(api)
    task_id = _sent(api, request_id)
    _recover(api)
    state = api.wait_run(request_id)
    assert state["status"] == "done"
    assert state["result"]["task_id"] == task_id
    assert api.fake.posted == []
    assert _actions(api) == [{"from": "running", "action": "followed"}]


def test_t_rec_1_killed_while_following(api: Api) -> None:
    request_id = _running(api)
    task_id = _sent(api, request_id)
    api.db(record_task, api.side.worker.connection, request_id, task_id, api.clock())
    result = {"task_id": task_id, "semaphore_status": "running", "warnings": []}
    api.db(write_result, api.side.worker.connection, request_id, result, api.clock())
    _recover(api)
    state = api.wait_run(request_id)
    assert (state["status"], state["result"]["semaphore_status"]) == ("done", "success")
    assert api.fake.posted == []


def test_t_rec_1_killed_before_the_last_move(api: Api) -> None:
    request_id = _running(api)
    task_id = _sent(api, request_id)
    api.fake.tasks[task_id]["steps"] = ["error"]
    api.db(record_task, api.side.worker.connection, request_id, task_id, api.clock())
    result = {"task_id": task_id, "semaphore_status": "error", "warnings": []}
    api.db(write_result, api.side.worker.connection, request_id, result, api.clock())
    _recover(api)
    state = api.wait_run(request_id)
    assert (state["status"], state["error"]["code"]) == ("failed", "task_failed")
    assert api.fake.posted == []


def test_t_req_3_killed_while_preparing(api: Api) -> None:
    api.svn.gate.clear()
    new = NewRequest("run", "agent-a", "1", "r", {"n": 1})
    request_id = api.db(api.side.store.create, new, api.clock()).request.id
    _recover(api)
    state = api.state(request_id).json()
    assert (state["status"], state["error"]["code"]) == ("refused", "interrupted")
    assert _actions(api) == [{"from": "preparing", "action": "refused"}]


def test_r_rec_1_pending(api: Api) -> None:
    waiting = api.deposit().json()["id"]
    assert _recover(api) == 0
    assert api.state(waiting).json()["status"] == "pending"
    api.clock.advance(1800)
    assert _recover(api) == 1
    assert _actions(api) == [{"from": "pending", "action": "expired"}]
    assert api.db(api.side.store.get, waiting).status == Status.EXPIRED


def test_r_rec_1_running_merge_left_to_lot_6(api: Api) -> None:
    new = NewRequest("merge", "agent-a", "1", "r", {"m": 1})
    store = api.side.store
    request_id = api.db(store.create, new, api.clock()).request.id
    payload = {"kind": "merge"}
    api.db(store.set_pending, request_id, payload, api.clock(), b"[]")
    api.db(approve_in_sql, api.side.worker.connection, request_id)
    api.db(store.transition, request_id, Status.APPROVED, Status.RUNNING, api.clock())
    assert _recover(api) == 0
    assert api.db(store.get, request_id).status == Status.RUNNING


def test_resume_of_a_request_no_longer_running(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    api.client.portal.call(api.side.runs.resume, request_id)
    assert api.wait_run(request_id)["status"] == "pending"
