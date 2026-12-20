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


async def _observe(
    runs: "Runs", request: Request, task: dict[str, object], result: dict[str, object]
) -> dict[str, object] | None:
    """Keep the state of the task, or end the request if the task ended.

    Args:
        runs: the executions.
        request: the running request.
        task: the task just read.
        result: the result so far.

    Returns:
        The result, or None once the request is finished.
    """
    status = task.get("status")
    if status in ENDS:
        end, code = ENDS[str(status)]
        payload = as_dict(load_canonical(request.payload or b"null"))
        revision = as_dict(payload.get("code")).get("revision")
        final = result | {
            "semaphore_status": status,
            "warnings": warnings(task, revision),
        }
        failure = Failure(code, {}, f"tâche terminée : {status}") if code else None
        await runs.finish(request, end, failure, final)
        return None
    if status != result["semaphore_status"]:
        result = result | {"semaphore_status": status}
        await runs.write(request.id, result)
    return result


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
    deadline = time.monotonic() + runs.timing.max_follow
    checked = False
    result: dict[str, object] | None = {
        "task_id": task_id,
        "semaphore_status": None,
        "warnings": [],
    }
    while result is not None:
        task = await _read(runs, task_id)
        if task is not None and not checked and not same_task(task, body):
            await _stop(runs, request, task_id)
            return
        if task is not None:
            checked = True
            result = await _observe(runs, request, task, result)
        if result is not None and time.monotonic() >= deadline:
            message = "suivi plus long que max_follow_seconds"
            failure = Failure("follow_timeout", {}, message)
            await runs.finish(request, Status.UNKNOWN, failure, result)
            return
        if result is not None:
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
