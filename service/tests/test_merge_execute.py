"""Execution of a signed merge against a real repository (§7.4, T-MRG-3, 5)."""

import asyncio

import pytest
from agent_support import serving
from svn_support import (
    BRANCH,
    SVN,
    Served,
    deposit_merge,
    on_branch,
    put,
    standard,
)

from angel_service.merge import execute
from angel_service.sources.svn import Answer, SvnError

real_commit = execute.commit
UNREADABLE = SvnError("svn info a échoué")


def _signed(api, served: Served, **others: int) -> str:
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "un\ndeux\n"))
    response = deposit_merge(api, revision, **others)
    assert response.status_code == 201, response.text
    request_id = response.json()["id"]
    api.approve(request_id)
    return request_id


def _log(served: Served, revision: int) -> str:
    url = f"{served.local}/trunk"
    return served.svn("log", "-r", str(revision), "--", url)


def test_t_mrg_ok_committed_with_its_lines(merge_api, served: Served) -> None:
    """R-MRG-13, R-LOG-3: the branch is kept; no diff in the journal."""
    request_id = _signed(merge_api, served)
    state = merge_api.wait_run(request_id)
    assert state["status"] == "done", state
    (commit,) = state["result"]["commits"]
    revision = commit["revision"]
    assert commit == {"repo": "playbooks", "status": "committed", "revision": revision}
    assert revision == served.last("trunk")
    lines = _log(served, revision).splitlines()
    assert "web: corrige le vhost" in lines
    first = lines.index(f"Angel-Request: {request_id}")
    assert lines[first : first + 5] == [
        f"Angel-Request: {request_id}",
        "Angel-Agent: agent-a",
        "Angel-Task: 1400",
        f"Angel-Source: {BRANCH}@{revision - 1}",
        "Angel-Approved-By: alice",
    ]
    content = served.svn("cat", f"{served.local}/trunk/a.txt")
    assert content == "un\ndeux\n"
    served.svn("info", f"{served.local}/{BRANCH}")  # R-MRG-13: branch kept
    journal = merge_api.journal.getvalue()
    assert '"repo": "playbooks"' in journal
    assert "deux" not in journal


def _trunk_moves_first(served: Served):
    """A commit before which the trunk of ``served`` changes."""

    async def commit(svn, folder, message, request_id):
        if folder.name == served.name:  # the working copy of that repository
            await asyncio.to_thread(
                served.change, "trunk", lambda copy: put(copy, "z.txt", "z\n")
            )
        return await real_commit(svn, folder, message, request_id)

    return commit


def test_t_mrg_3_trunk_moved_before_the_commit(
    merge_api, served: Served, monkeypatch
) -> None:
    """R-MRG-11: trunk_moved, no update nor retry."""
    monkeypatch.setattr(execute, "commit", _trunk_moves_first(served))
    request_id = _signed(merge_api, served)
    state = merge_api.wait_run(request_id)
    assert state["status"] == "failed"
    assert state["error"]["code"] == "trunk_moved"
    assert state["result"]["commits"] == [
        {"repo": "playbooks", "status": "failed", "revision": None}
    ]
    log = served.svn("log", f"{served.local}/trunk")
    assert f"Angel-Request: {request_id}" not in log


@pytest.fixture
def two(data, write, state_dir, served: Served):
    roles = served.another("roles")
    standard(roles)
    data["svn"]["binary"] = SVN
    data["repositories"] = [
        {"name": "playbooks", "url": served.url, "trunk": "trunk"},
        {"name": "roles", "url": roles.url, "trunk": "trunk"},
    ]
    with serving(write(data), state_dir, real_svn=True, deposit_wait=30) as api:
        yield api, roles


def test_t_mrg_5_second_repository_fails(two, served: Served, monkeypatch) -> None:
    api, roles = two
    monkeypatch.setattr(execute, "commit", _trunk_moves_first(roles))
    second = on_branch(roles, lambda copy: put(copy, "b.txt", "rôle\n"))
    request_id = _signed(api, served, roles=second)
    state = api.wait_run(request_id)
    assert state["status"] == "failed"
    assert state["error"]["code"] == "trunk_moved"
    first, failed = state["result"]["commits"]
    assert first["status"] == "committed"
    assert first["revision"] == served.last("trunk")
    assert failed == {"repo": "roles", "status": "failed", "revision": None}


def test_r_mrg_12_first_fails_next_not_attempted(
    two, served: Served, monkeypatch
) -> None:
    api, roles = two
    monkeypatch.setattr(execute, "commit", _trunk_moves_first(served))
    second = on_branch(roles, lambda copy: put(copy, "b.txt", "rôle\n"))
    request_id = _signed(api, served, roles=second)
    state = api.wait_run(request_id)
    assert [item["status"] for item in state["result"]["commits"]] == [
        "failed",
        "not_attempted",
    ]


@pytest.mark.parametrize(
    "case",
    [
        (True, SvnError("svn commit : délai dépassé"), "done", None),
        (
            False,
            SvnError("svn commit : délai dépassé"),
            "unknown",
            "commit_unconfirmed",
        ),
        (True, Answer(1, b"", frozenset({"E165001"})), "done", None),
        (False, Answer(1, b"", frozenset({"E165001"})), "failed", "svn_error"),
        (False, Answer(0, b"", frozenset()), "unknown", "commit_unconfirmed"),
    ],
)
def test_r_mrg_12_commit_without_clear_answer(
    merge_api, served: Served, monkeypatch, case
) -> None:
    commits, answer, status, code = case

    async def commit(svn, folder, message, request_id):
        if commits:
            await real_commit(svn, folder, message, request_id)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(execute, "commit", commit)
    request_id = _signed(merge_api, served)
    state = merge_api.wait_run(request_id)
    assert state["status"] == status
    assert (state["error"] or {}).get("code") == code


def test_r_mrg_1_stale_when_the_branch_moved_after_signing(
    merge_api, served: Served
) -> None:
    revision = on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = deposit_merge(merge_api, revision).json()["id"]
    on_branch(served, lambda copy: put(copy, "a.txt", "trois\n"))
    merge_api.approve(request_id)
    state = merge_api.wait_run(request_id)
    assert state["status"] == "stale"
    assert state["error"]["details"]["refusal"] == "branch_moved"
    assert served.last("trunk") < revision


def test_svn_unreadable_before_the_commit(
    merge_api, served: Served, monkeypatch
) -> None:
    async def failing(*_arguments):
        raise UNREADABLE

    revision = on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
    request_id = deposit_merge(merge_api, revision).json()["id"]
    monkeypatch.setattr(execute, "prepare_one", failing)
    merge_api.approve(request_id)
    state = merge_api.wait_run(request_id)
    assert state["status"] == "failed"
    assert state["error"]["code"] == "svn_error"


def test_repository_no_longer_configured(
    data, write, state_dir, served: Served
) -> None:
    roles = served.another("roles")
    standard(roles)
    data["svn"]["binary"] = SVN
    data["repositories"] = [
        {"name": "playbooks", "url": served.url, "trunk": "trunk"},
        {"name": "roles", "url": roles.url, "trunk": "trunk"},
    ]
    with serving(write(data), state_dir, real_svn=True, deposit_wait=30) as api:
        first = on_branch(served, lambda copy: put(copy, "a.txt", "deux\n"))
        second = on_branch(roles, lambda copy: put(copy, "b.txt", "rôle\n"))
        request_id = deposit_merge(api, first, roles=second).json()["id"]
    del data["repositories"][1]
    with serving(write(data), state_dir, real_svn=True, deposit_wait=30) as api:
        api.approve(request_id)
        state = api.wait_run(request_id)
    assert state["status"] == "stale"
    assert state["error"]["details"]["refusal"] == "repository_not_found"
