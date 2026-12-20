"""Execution of a signed run (§6.3): T-RUN-1, 5, 6, 9, 11, R-RUN-5 to 11."""

import json

import pytest
from agent_support import Api, serving

from angel_service.refusal import Refusal


@pytest.fixture
def api(config_file, state_dir):
    with serving(config_file, state_dir, deposit_wait=5, poll_interval=0.01) as served:
        yield served


def _signed(api: Api, **run: object) -> str:
    """A request deposited, pending, then signed."""
    body = {"template": "deploy-web", "limit": ["web1.example.org"], **run}
    response = api.deposit(run=body)
    assert response.status_code == 201, response.text
    request_id = response.json()["id"]
    api.approve(request_id)
    return request_id


def _events(api: Api) -> list[dict]:
    return [json.loads(line) for line in api.journal.getvalue().splitlines()]


def test_run_done(api: Api) -> None:
    """R-LOG-3: no value of extra_vars in the journal."""
    request_id = _signed(api, check=True, diff=True, extra_vars={"motd": "été"})
    state = api.wait_run(request_id)
    assert state["status"] == "done"
    assert state["approved_by"] == "alice"
    assert state["result"] == {
        "task_id": 7712,
        "semaphore_status": "success",
        "warnings": [],
    }
    assert api.fake.posted == [
        {
            "template_id": 42,
            "message": f"angel {request_id}",
            "environment": '{"motd":"été"}',
            "params": {"limit": ["web1.example.org"], "dry_run": True, "diff": True},
        }
    ]
    names = [e["event"] for e in _events(api) if e["request_id"] == request_id]
    assert names[-3:] == [
        "execution.dispatched",
        "request.state_changed",
        "execution.finished",
    ]
    assert "été" not in api.journal.getvalue()


def test_r_run_6_empty_options_left_out(api: Api) -> None:
    request_id = _signed(api, limit=[], tags=["vhost"])
    api.wait_run(request_id)
    assert api.fake.posted == [
        {
            "template_id": 42,
            "message": f"angel {request_id}",
            "params": {"tags": ["vhost"]},
        }
    ]


@pytest.mark.parametrize(
    ("status", "code"), [("error", "task_failed"), ("stopped", "task_stopped")]
)
def test_task_ends_badly(api: Api, status: str, code: str) -> None:
    api.fake.progress = ["running", status]
    state = api.wait_run(_signed(api))
    assert (state["status"], state["error"]["code"]) == ("failed", code)
    assert state["result"]["semaphore_status"] == status


def test_t_run_1_template_changed(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    api.fake.templates[42]["playbook"] = "autre.yml"
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert state["status"] == "stale"
    assert state["error"]["code"] == "source_changed"
    assert state["error"]["details"] == {"fields": ["template.playbook"]}
    assert api.fake.posted == []


def test_t_run_1_trunk_changed(api: Api, monkeypatch) -> None:
    request_id = api.deposit().json()["id"]

    async def moved(_repository: object) -> int:
        return 1201

    monkeypatch.setattr(api.svn, "last_changed_revision", moved)
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert state["error"]["details"] == {"fields": ["code.revision"]}
    assert api.fake.posted == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("allow_override_limit", True),
        ("limit", ["db"]),
        ("tags", []),
        ("skip_tags", ["x"]),
        ("allow_debug", True),
        ("hide_dry_run", False),
        ("galaxy_option", "nouveau"),
    ],
)
def test_t_run_9_task_params_changed(api: Api, field: str, value: object) -> None:
    request_id = api.deposit().json()["id"]
    api.fake.templates[42]["task_params"][field] = value
    api.approve(request_id)
    state = api.wait_run(request_id)
    if field == "allow_override_limit":
        # The same value: nothing changed, the run goes on.
        assert state["status"] == "done"
        return
    assert state["status"] == "stale"
    fields = state["error"]["details"]["fields"]
    assert f"template.task_params.{field}" in fields
    assert set(fields) <= {f"template.task_params.{field}", f"effective.{field}"}
    assert api.fake.posted == []


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (
            lambda f: f.environments[5].update(json='{"motd":"salut"}'),
            "sources.environments",
        ),
        (
            lambda f: f.inventories[3].update(inventory="autres-hôtes"),
            "sources.inventory.sha256",
        ),
        (
            lambda f: f.repositories[4].update(git_branch="branches/x"),
            "sources.repository.sha256",
        ),
        (
            lambda f: f.environments[5]["secrets"].append({"name": "b", "type": "env"}),
            "sources.environments",
        ),
    ],
)
def test_t_run_11_source_content_changed(api: Api, change, field: str) -> None:
    request_id = api.deposit().json()["id"]
    change(api.fake)
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert state["status"] == "stale"
    assert state["error"]["details"] == {"fields": [field]}
    assert api.fake.posted == []


def test_t_run_11_environments_reordered(api: Api) -> None:
    api.fake.environments[6] = {"id": 6, "name": "prod", "json": "{}"}
    api.fake.templates[42]["environment_ids"] = [5, 6]
    request_id = api.deposit().json()["id"]
    api.fake.templates[42]["environment_ids"] = [6, 5]
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert state["status"] == "stale"
    assert "sources.environments" in state["error"]["details"]["fields"]
    assert api.fake.posted == []


def test_template_now_refused_is_stale(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    api.fake.templates[42]["app"] = "terraform"
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert state["status"] == "stale"
    assert state["error"]["details"] == {
        "fields": [],
        "refusal": "template_unsupported",
    }


def test_source_unreachable_before_execution(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    api.svn.error = Refusal(code="svn_error", message="svn info a échoué")
    api.approve(request_id)
    state = api.wait_run(request_id)
    assert (state["status"], state["error"]["code"]) == ("failed", "svn_error")
    assert api.fake.posted == []


def test_t_run_5_other_params_stopped(api: Api) -> None:
    api.fake.task_changes = {"params": {"limit": ["web2.example.org"]}}
    state = api.wait_run(_signed(api))
    assert (state["status"], state["error"]["code"]) == ("failed", "params_mismatch")
    assert api.fake.stopped == [7712]
    assert state["result"]["task_id"] == 7712


def test_t_run_5_other_template_stopped(api: Api) -> None:
    api.fake.task_changes = {"template_id": 43}
    state = api.wait_run(_signed(api))
    assert state["error"]["code"] == "params_mismatch"


def test_t_run_5_empty_params_added_by_semaphore(api: Api) -> None:
    api.fake.task_changes = {
        "params": {"limit": ["web1.example.org"], "debug": False, "tags": []}
    }
    assert api.wait_run(_signed(api))["status"] == "done"


@pytest.mark.parametrize("answer", ["cut_created", "error_created"])
def test_t_run_6_answer_lost_task_created(api: Api, answer: str) -> None:
    """R-RUN-7, R-RUN-8: the POST is sent once; a lost answer is searched."""
    api.fake.post_answer = answer
    state = api.wait_run(_signed(api))
    assert state["status"] == "done"
    assert state["result"]["task_id"] == 7712
    assert len(api.fake.posted) == 1


@pytest.mark.parametrize("answer", ["cut", "error_lost"])
def test_t_run_6_answer_lost_no_task(api: Api, answer: str) -> None:
    """R-RUN-7, R-RUN-8: the POST is sent once; a lost answer is searched."""
    api.fake.post_answer = answer
    state = api.wait_run(_signed(api))
    assert (state["status"], state["error"]["code"]) == (
        "unknown",
        "dispatch_unconfirmed",
    )
    assert state["result"] is None
    assert len(api.fake.posted) == 1


def test_r_rec_2_task_of_another_user_ignored(api: Api) -> None:
    api.fake.post_answer = "cut_created"
    api.fake.task_changes = {"user_id": 99}
    state = api.wait_run(_signed(api))
    assert state["status"] == "unknown"


def test_r_rec_2_two_tasks_found(api: Api) -> None:
    api.fake.post_answer = "cut"
    request_id = api.deposit().json()["id"]
    message = {"template_id": 42, "message": f"angel {request_id}", "params": {}}
    api.fake.create_task(message)
    api.fake.create_task(message)
    api.approve(request_id)
    assert api.wait_run(request_id)["status"] == "unknown"


def test_r_run_9_rejected(api: Api) -> None:
    api.fake.post_answer = "rejected"
    state = api.wait_run(_signed(api))
    assert (state["status"], state["error"]["code"]) == ("failed", "task_rejected")
    assert state["error"]["details"] == {"status": 400}
    assert len(api.fake.posted) == 1


@pytest.mark.parametrize(
    ("commit", "warned"),
    [("1201", True), ("1200", False), ("abc", False), (None, False)],
)
def test_r_run_10_revision_mismatch(api: Api, commit, warned: bool) -> None:
    api.fake.task_changes = {"commit_hash": commit}
    state = api.wait_run(_signed(api))
    assert state["status"] == "done"
    warnings = state["result"]["warnings"]
    if warned:
        assert warnings == [
            {
                "code": "revision_mismatch",
                "message": "révision 1201 exécutée, 1200 signée",
                "details": {"signed": 1200, "executed": 1201},
            }
        ]
    else:
        assert warnings == []


def test_r_run_11_follow_too_long(api: Api) -> None:
    api.fake.progress = ["running"]
    state = api.wait_run(_signed(api))
    assert (state["status"], state["error"]["code"]) == ("unknown", "follow_timeout")
    assert state["result"] == {
        "task_id": 7712,
        "semaphore_status": "running",
        "warnings": [],
    }


def test_follow_survives_unreadable_reads(api: Api) -> None:
    api.fake.flaky = {"/api/project/1/tasks/7712": 3, "/api/user": 2}
    api.fake.post_answer = "cut_created"
    assert api.wait_run(_signed(api))["status"] == "done"


def test_r_rec_5_stop_interrupts_follow_only(api: Api) -> None:
    api.fake.progress = ["running"]
    request_id = _signed(api)
    while not api.fake.posted:
        pass
    api.client.portal.call(api.side.runs.stop)
    assert api.state(request_id).json()["status"] == "running"


def test_approved_twice_starts_once(api: Api) -> None:
    api.fake.progress = ["running", "running", "success"]
    request_id = _signed(api)
    api.client.portal.call(api.side.runs.approved, request_id)
    api.wait_run(request_id)
    assert len(api.fake.posted) == 1


def test_not_approved_is_not_executed(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    api.client.portal.call(api.side.runs.approved, request_id)
    assert api.wait_run(request_id)["status"] == "pending"
    assert api.fake.posted == []


def test_r_ui_6_refresh_moves_pending_to_stale(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    request = api.db(api.side.store.get, request_id)
    api.client.portal.call(api.side.runs.refresh, request)
    assert api.state(request_id).json()["status"] == "pending"
    api.fake.templates[42]["playbook"] = "autre.yml"
    api.svn.error = Refusal(code="svn_error", message="svn info a échoué")
    api.client.portal.call(api.side.runs.refresh, request)
    assert api.state(request_id).json()["status"] == "pending"
    api.svn.error = None
    api.client.portal.call(api.side.runs.refresh, request)
    state = api.state(request_id).json()
    assert (state["status"], state["approved_by"]) == ("stale", None)
    assert state["error"]["details"] == {"fields": ["template.playbook"]}
    stale = api.db(api.side.store.get, request_id)
    api.client.portal.call(api.side.runs.refresh, stale)


def test_r_ui_6_refresh_too_late(api: Api) -> None:
    request_id = api.deposit().json()["id"]
    request = api.db(api.side.store.get, request_id)
    api.fake.templates[42]["playbook"] = "autre.yml"
    api.clock.advance(1800)
    api.client.portal.call(api.side.runs.refresh, request)
    assert api.state(request_id).json()["status"] == "expired"


def _output(api: Api, request_id: str, offset: int = 0) -> dict:
    params = {"agent": "agent-a", "offset": offset}
    response = api.client.get(f"/v1/requests/{request_id}/output", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_t_api_4_output_of_a_task(api: Api) -> None:
    api.fake.outputs[7712] = [
        {"id": 1, "task_id": 7712, "output": "\x1b[0;32mok: [web1]\x1b[0m"},
        {"id": 2, "task_id": 7712, "output": "\x1b]0;titre\x07PLAY RECAP été"},
        {"id": 3, "task_id": 7712, "output": None},
    ]
    api.fake.progress = ["running"]
    request_id = _signed(api)
    while api.state(request_id).json()["result"] is None:
        pass
    running = _output(api, request_id)
    assert running == {
        "text": "ok: [web1]\nPLAY RECAP été\n",
        "next_offset": 26,
        "complete": False,
    }
    api.wait_run(request_id)
    assert _output(api, request_id, 26) == {
        "text": "",
        "next_offset": 26,
        "complete": True,
    }
    assert _output(api, request_id, 11)["text"] == "PLAY RECAP été\n"


def test_r_api_2_output_in_chunks_of_64_kib(api: Api) -> None:
    api.fake.outputs[7712] = [{"output": "é" * 40000}, {"output": "x" * 10}]
    request_id = _signed(api)
    api.wait_run(request_id)
    first = _output(api, request_id)
    assert len(first["text"].encode()) <= 64 * 1024
    assert (first["next_offset"], first["complete"]) == (32768, False)
    second = _output(api, request_id, first["next_offset"])
    assert first["text"] + second["text"] == "é" * 40000 + "\n" + "x" * 10 + "\n"
    assert second["complete"] is True


def test_output_with_semaphore_down(api: Api) -> None:
    request_id = _signed(api)
    api.wait_run(request_id)
    api.fake.status["/api/project/1/tasks/7712/output"] = 500
    response = api.client.get(
        f"/v1/requests/{request_id}/output", params={"agent": "agent-a"}
    )
    assert (response.status_code, response.json()["error"]["code"]) == (
        502,
        "semaphore_error",
    )


def test_unexpected_user_answer(api: Api) -> None:
    api.fake.post_answer = "cut_created"
    api.fake.raw["/api/user"] = b"[]"
    assert api.wait_run(_signed(api))["status"] == "unknown"
