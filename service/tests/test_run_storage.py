"""Writes of an execution, and what the database forbids (R-REC-4)."""

import sqlite3

import pytest

from angel_service.run.task import same_task
from angel_service.state import Status
from angel_service.storage.records import NotPendingError
from angel_service.storage.runs import read_submission, record_task, write_result


def test_task_recorded_once(fx) -> None:
    request = fx.reach(Status.RUNNING, 1)
    record_task(fx.database, request.id, 7712, fx.now)
    with pytest.raises(NotPendingError):
        record_task(fx.database, request.id, 7713, fx.now)
    with pytest.raises(sqlite3.IntegrityError, match="tâche déjà enregistrée"):
        fx.database.execute(
            "UPDATE requests SET task_id = 1 WHERE id = ?", (request.id,)
        )
    assert fx.store.get(request.id).task_id == 7712


def test_result_only_while_running(fx) -> None:
    approved = fx.reach(Status.APPROVED, 1)
    with pytest.raises(NotPendingError):
        record_task(fx.database, approved.id, 7712, fx.now)
    with pytest.raises(NotPendingError):
        write_result(fx.database, approved.id, {"task_id": 1}, fx.now)
    done = fx.reach(Status.DONE, 2)
    with pytest.raises(sqlite3.IntegrityError, match="pendant l'exécution"):
        fx.database.execute(
            "UPDATE requests SET result = x'00' WHERE id = ?", (done.id,)
        )


def test_dispatch_time_set_once(fx) -> None:
    running = fx.reach(Status.RUNNING, 1)
    assert running.dispatched_at == "2026-01-15T10:00:00Z"
    with pytest.raises(sqlite3.IntegrityError, match="envoi déjà enregistré"):
        fx.database.execute(
            "UPDATE requests SET dispatched_at = 'x' WHERE id = ?", (running.id,)
        )
    assert fx.reach(Status.FAILED, 2).dispatched_at is None


def test_submission_of_a_missing_request(fx) -> None:
    with pytest.raises(LookupError):
        read_submission(fx.database, "absent")


@pytest.mark.parametrize("params", [None, "x", []])
def test_same_task_with_odd_params(params) -> None:
    body = {"template_id": 42, "params": {"limit": ["w"]}}
    assert not same_task({"template_id": 42, "params": params}, body)
