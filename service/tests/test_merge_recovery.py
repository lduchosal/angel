"""A merge cut short by a stop: never committed twice (R-REC-1, 3, 4, 5).

T-REC-1 for merges: a SIGKILL leaves the database as its last transaction wrote it.
Killed after the signature, the merge is executed from step 1 of §7.4; killed once
running, each commit begun is searched, none is made again.
"""

import asyncio
import dataclasses
import json
import time

from agent_support import approve_in_sql
from svn_support import BRANCH, Served, deposit_merge, on_branch, put

from angel_service.merge import execute
from angel_service.run.recovery import recover
from angel_service.state import Status
from angel_service.storage.records import NewRequest
from angel_service.storage.runs import write_result

real_commit = execute.commit


def _running(api, repo: str, trunk: int, commits: list | None, *more: str) -> str:
    """A merge recorded as running, its commits as given."""
    parts = [
        {
            "repo": name,
            "branch": BRANCH,
            "branch_revision": trunk,
            "trunk_revision": trunk,
            "diff_sha256": "ab" * 32,
            "files": [],
        }
        for name in (repo, *more)
    ]
    payload = {
        "version": 1,
        "kind": "merge",
        "agent": "agent-a",
        "task": "1400",
        "message": "m",
        "merges": parts,
    }
    store, connection = api.side.store, api.side.worker.connection
    new = NewRequest("merge", "agent-a", "1400", "r", {"m": 1})
    request_id = api.db(store.create, new, api.clock()).request.id
    api.db(store.set_pending, request_id, payload, api.clock(), b"[]")
    api.db(approve_in_sql, connection, request_id)
    api.db(store.transition, request_id, Status.APPROVED, Status.RUNNING, api.clock())
    if commits is not None:
        result = {"commits": commits}
        api.db(write_result, connection, request_id, result, api.clock())
    return request_id


def _started(repo: str = "playbooks") -> list:
    return [{"repo": repo, "status": "started", "revision": None}]


def _recovered(api, request_id: str) -> dict:
    assert api.client.portal.call(recover, api.side.runs) == 1
    state = api.wait_run(request_id)
    lines = [json.loads(line) for line in api.journal.getvalue().splitlines()]
    actions = [line["details"] for line in lines if line["event"] == "recovery.action"]
    assert actions == [{"from": "running", "action": "searched"}]
    return state


def test_r_rec_3_commit_found(merge_api, served: Served) -> None:
    trunk = served.last("trunk")
    request_id = _running(merge_api, "playbooks", trunk, _started())
    message = f"m\n\nAngel-Request: {request_id}\n"
    served.change("trunk", lambda copy: put(copy, "c.txt", "c\n"), message)
    state = _recovered(merge_api, request_id)
    assert state["status"] == "done"
    assert state["result"]["commits"] == [
        {"repo": "playbooks", "status": "committed", "revision": served.last("trunk")}
    ]


def test_r_rec_3_commit_not_found(merge_api, served: Served) -> None:
    served.change("trunk", lambda copy: put(copy, "c.txt", "c\n"), "autre")
    request_id = _running(merge_api, "playbooks", served.last("trunk") - 1, _started())
    state = _recovered(merge_api, request_id)
    assert state["status"] == "unknown"
    assert state["error"]["code"] == "commit_unconfirmed"
    assert state["result"]["commits"][0]["status"] == "unknown"


def test_r_rec_3_repository_no_longer_configured(merge_api, served: Served) -> None:
    request_id = _running(merge_api, "absent", 1, _started("absent"))
    assert _recovered(merge_api, request_id)["status"] == "unknown"


def test_r_rec_4_commit_never_begun_is_not_made(merge_api, served: Served) -> None:
    trunk = served.last("trunk")
    for commits in (None, [{"repo": "playbooks", "status": "not_attempted"}]):
        request_id = _running(merge_api, "playbooks", trunk, commits)
        merge_api.client.portal.call(merge_api.side.runs.resume, request_id)
        state = merge_api.wait_run(request_id)
        assert state["status"] == "failed"
        assert state["error"]["code"] == "interrupted"
    assert served.last("trunk") == trunk


def _slow(seconds: float):
    async def commit(svn, folder, message, request_id):
        await asyncio.sleep(seconds)
        return await real_commit(svn, folder, message, request_id)

    return commit


def _committing(api, served: Served) -> str:
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = deposit_merge(api, revision).json()["id"]
    api.approve(request_id)
    deadline = time.monotonic() + 60
    while request_id not in api.side.runs.committing:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return request_id


def test_r_rec_5_commit_under_way_ends(merge_api, served: Served, monkeypatch) -> None:
    monkeypatch.setattr(execute, "commit", _slow(0.5))
    request_id = _committing(merge_api, served)
    merge_api.client.portal.call(merge_api.side.runs.stop)
    state = merge_api.state(request_id).json()
    assert state["status"] == "done"


def test_r_rec_5_commit_too_long_is_cut(merge_api, served: Served, monkeypatch) -> None:
    runs = merge_api.side.runs
    runs.timing = dataclasses.replace(runs.timing, commit_grace=0.1)
    monkeypatch.setattr(execute, "commit", _slow(30))
    request_id = _committing(merge_api, served)
    merge_api.client.portal.call(runs.stop)
    state = merge_api.state(request_id).json()
    assert state["status"] == "running"
    assert state["result"]["commits"][0]["status"] == "started"


def test_r_rec_5_no_commit_begins_once_stopping(merge_api, served: Served) -> None:
    trunk = served.last("trunk")
    merge_api.side.runs.stopping = True
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = deposit_merge(merge_api, revision).json()["id"]
    merge_api.approve(request_id)
    state = merge_api.wait_run(request_id)
    assert state["status"] == "running"
    assert served.last("trunk") == trunk


def test_r_rec_3_commits_already_found_are_kept(merge_api, served: Served) -> None:
    done = {"repo": "playbooks", "status": "committed", "revision": 3}
    started = {"repo": "absent", "status": "started", "revision": None}
    request_id = _running(merge_api, "playbooks", 1, [done, started], "absent")
    state = _recovered(merge_api, request_id)
    assert state["status"] == "unknown"
    assert state["result"]["commits"][0] == done


def test_t_rec_1_merge_killed_after_signature(merge_api, served: Served) -> None:
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = deposit_merge(merge_api, revision).json()["id"]
    merge_api.db(approve_in_sql, merge_api.side.worker.connection, request_id)
    assert merge_api.client.portal.call(recover, merge_api.side.runs) == 1
    assert merge_api.wait_run(request_id)["status"] == "done"
    log = served.svn("log", f"{served.local}/trunk")
    assert log.count(f"Angel-Request: {request_id}") == 1


def test_t_rec_1_merge_killed_after_its_last_commit(merge_api, served) -> None:
    trunk = served.last("trunk")
    done = [{"repo": "playbooks", "status": "committed", "revision": trunk}]
    request_id = _running(merge_api, "playbooks", trunk, done)
    state = _recovered(merge_api, request_id)
    assert state["status"] == "done"
    assert state["result"]["commits"] == done
    assert served.last("trunk") == trunk
