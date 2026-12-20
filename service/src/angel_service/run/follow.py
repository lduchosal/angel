"""Follow-up of a task until its end (§6.3, steps 5 and 6, R-RUN-10, R-RUN-11)."""

import asyncio
import contextlib
import re
import time
from typing import TYPE_CHECKING

from angel_service.run.task import same_task
from angel_service.signature.canonical import load_canonical
from angel_service.sources.semaphore import SemaphoreError
from angel_service.state import Status
from angel_service.storage.records import Failure, Request
from angel_service.web.display import as_dict

if TYPE_CHECKING:
    from angel_service.run.execute import Runs

# Terminal states of a task (annex B), and what they make of the request.
ENDS = {
    "success": (Status.DONE, None),
    "error": (Status.FAILED, "task_failed"),
    "stopped": (Status.FAILED, "task_stopped"),
}
REVISION = re.compile(r"\d+", re.ASCII)


def warnings(task: dict[str, object], revision: object) -> list[dict[str, object]]:
    """revision_mismatch when the task ran another revision (R-RUN-10).

    Args:
        task: the task, at its end.
        revision: code.revision of the payload.

    Returns:
        The warnings of the result.
    """
    commit = task.get("commit_hash")
    if not isinstance(commit, str) or REVISION.fullmatch(commit) is None:
        return []
    if int(commit) == revision:
        return []
    return [
        {
            "code": "revision_mismatch",
            "message": f"révision {commit} exécutée, {revision} signée",
            "details": {"signed": revision, "executed": int(commit)},
        }
    ]


async def _read(runs: "Runs", task_id: int) -> dict[str, object] | None:
    """The task, or None when Semaphore cannot be read this time.

    Args:
        runs: the executions.
        task_id: the task.

    Returns:
        The task.
    """
    try:
        return await runs.context.sources.semaphore.get_object(f"/tasks/{task_id}")
    except SemaphoreError:
        return None  # a GET may be tried again (R-RUN-7)


async def follow_task(
    runs: "Runs", request: Request, task_id: int, body: dict[str, object]
) -> None:
    """Check the task once, then read it every poll interval until its end.

    Args:
        runs: the executions, for the sources, the timing and the writes.
        request: the running request.
        task_id: its task.
        body: the body of the POST, to compare with the task (step 5).
    """
    payload = as_dict(load_canonical(request.payload or b"null"))
    revision = as_dict(payload.get("code")).get("revision")
    deadline = time.monotonic() + runs.timing.max_follow
    checked = False
    result: dict[str, object] = {
        "task_id": task_id,
        "semaphore_status": None,
        "warnings": [],
    }
    while True:
        task = await _read(runs, task_id)
        if task is not None:
            if not checked and not same_task(task, body):
                await _stop(runs, request, task_id)
                return
            checked = True
            status = task.get("status")
            if status != result["semaphore_status"]:
                result = result | {"semaphore_status": status}
                if status not in ENDS:
                    await runs.write(request.id, result)
            if status in ENDS:
                end, code = ENDS[str(status)]
                result["warnings"] = warnings(task, revision)
                failure = (
                    Failure(code, {}, f"tâche terminée : {status}") if code else None
                )
                await runs.finish(request, end, failure, result)
                return
        if time.monotonic() >= deadline:
            message = "suivi plus long que max_follow_seconds"
            failure = Failure("follow_timeout", {}, message)
            await runs.finish(request, Status.UNKNOWN, failure, result)
            return
        await asyncio.sleep(runs.timing.poll)


async def _stop(runs: "Runs", request: Request, task_id: int) -> None:
    """Stop a task created with other params, then fail (§6.3, step 5).

    Args:
        runs: the executions.
        request: the running request.
        task_id: the task to stop.
    """
    with contextlib.suppress(SemaphoreError):
        await runs.context.sources.semaphore.post(f"/tasks/{task_id}/stop", {})
    result = {"task_id": task_id, "semaphore_status": "stopping", "warnings": []}
    message = "tâche créée avec d'autres paramètres, arrêtée"
    failure = Failure("params_mismatch", {}, message)
    await runs.finish(request, Status.FAILED, failure, result)
