"""Execution of a signed run (§6.3): one POST, then the follow-up."""

import asyncio
import dataclasses
from collections.abc import Callable, Coroutine

from angel_service.config import Config
from angel_service.journal import Event, Subject
from angel_service.merge.execute import execute_merge, resume_merge
from angel_service.refusal import Refusal
from angel_service.run.follow import follow_task, search_task
from angel_service.run.freshness import Freshness, RunContext
from angel_service.run.task import task_body
from angel_service.signature.canonical import load_canonical
from angel_service.sources.semaphore import SemaphoreError
from angel_service.state import Status
from angel_service.storage.records import Failure, Request, found
from angel_service.storage.runs import record_task, write_result
from angel_service.web.display import as_dict

SEARCH_SECONDS = 60.0
COMMIT_GRACE_SECONDS = 30.0
CLIENT_ERRORS = range(400, 500)


@dataclasses.dataclass(frozen=True)
class Timing:
    """Pauses and limits of the follow-up and of a commit, in seconds."""

    poll: float
    max_follow: float
    search: float = SEARCH_SECONDS
    commit_grace: float = COMMIT_GRACE_SECONDS

    @classmethod
    def of(cls, config: Config) -> "Timing":
        """The timing of section [semaphore].

        Args:
            config: the configuration.

        Returns:
            poll_interval_seconds, max_follow_seconds, and 60 s of search.
        """
        semaphore = config.semaphore
        return cls(semaphore.poll_interval_seconds, semaphore.max_follow_seconds)


class Runs(Freshness):
    """Execute signed runs in the background, one task per request."""

    def __init__(self, context: RunContext, timing: Timing) -> None:
        """Execute with these sources and pauses.

        Args:
            context: database, sources, journal and clock.
            timing: pauses and limits of the follow-up.
        """
        super().__init__(context)
        self.timing = timing
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self.stopping = False
        self.committing: set[str] = set()

    def approved(self, request_id: str) -> None:
        """Start the execution of a request just approved.

        Args:
            request_id: the request.
        """
        self._spawn(request_id, self._execute)

    def resume(self, request_id: str) -> None:
        """Take up a running request after a restart (R-REC-1).

        Its task is followed, or searched first when its number was not
        recorded; it is never sent again.

        Args:
            request_id: a running run.
        """
        self._spawn(request_id, self._resume)

    def _spawn(
        self, request_id: str, work: Callable[[str], Coroutine[None, None, None]]
    ) -> None:
        """Run ``work`` in the background, once at a time per request.

        Args:
            request_id: the request.
            work: the execution or its resumption.
        """
        if request_id not in self._tasks:
            task = asyncio.create_task(work(request_id))
            self._tasks[request_id] = task
            task.add_done_callback(lambda _done: self._tasks.pop(request_id, None))

    def running(self, request_id: str) -> asyncio.Task[None] | None:
        """The execution of a request, if it runs in this process.

        Args:
            request_id: the request.

        Returns:
            Its task, or None.
        """
        return self._tasks.get(request_id)

    async def stop(self) -> None:
        """Let a commit end, then interrupt the rest (R-REC-5).

        No commit begins once stopping; one under way has commit_grace seconds. The
        requests keep their state, for the recovery.
        """
        self.stopping = True
        busy = [task for key, task in self._tasks.items() if key in self.committing]
        if busy:
            await asyncio.wait(busy, timeout=self.timing.commit_grace)
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def move(
        self, request_id: str, start: Status, end: Status, failure: Failure | None
    ) -> None:
        """One transition, through the database thread.

        Args:
            request_id: the request.
            start: the state it must be in.
            end: the new state.
            failure: the code of §10.4, if any.
        """
        context = self.context
        await context.worker.run(
            context.store.transition, request_id, start, end, context.clock(), failure
        )

    async def _execute(self, request_id: str) -> None:
        """Check the sources, dispatch once, then follow (§6.3).

        Args:
            request_id: an approved request.
        """
        context = self.context
        request = found(await context.worker.run(context.store.get, request_id))
        if request.status != Status.APPROVED:
            return
        if request.kind == "merge":  # never to Semaphore
            await execute_merge(self, request)
            return
        try:
            stale = await self.changes(request)
        except Refusal as refusal:
            failure = Failure(refusal.code, refusal.details, refusal.message)
            await self.move(request_id, Status.APPROVED, Status.FAILED, failure)
            return
        if stale is not None:
            await self.move(request_id, Status.APPROVED, Status.STALE, stale)
            return
        await self.move(request_id, Status.APPROVED, Status.RUNNING, None)
        payload = as_dict(load_canonical(request.payload or b"null"))
        body = task_body(request_id, payload)
        task_id = await self._dispatch(request, body)
        if task_id is not None:
            await self.follow(request, task_id, body)

    async def _dispatch(self, request: Request, body: dict[str, object]) -> int | None:
        """POST the task once; find it if the answer was lost (R-RUN-7 to 9).

        Args:
            request: the running request.
            body: the body of the POST.

        Returns:
            The task recorded, or None once the request is finished.
        """
        semaphore = self.context.sources.semaphore
        try:
            answer = await semaphore.post("/tasks", body)
            number = as_dict(answer).get("id")
            task_id = number if isinstance(number, int) and number > 0 else None
        except SemaphoreError as error:
            if error.status in CLIENT_ERRORS:
                failure = Failure("task_rejected", {"status": error.status}, str(error))
                await self.finish(request, Status.FAILED, failure, None)
                return None
            task_id = None
        return await self._adopt(request, body, task_id)

    async def _resume(self, request_id: str) -> None:
        """Follow a running request again; never send its task again (R-REC-4).

        Args:
            request_id: a running run.
        """
        context = self.context
        request = found(await context.worker.run(context.store.get, request_id))
        if request.status != Status.RUNNING:
            return
        if request.kind == "merge":
            await resume_merge(self, request)
            return
        body = task_body(
            request_id, as_dict(load_canonical(request.payload or b"null"))
        )
        task_id = request.task_id or await self._adopt(request, body, None)
        if task_id is not None:
            await self.follow(request, task_id, body)

    async def _adopt(
        self, request: Request, body: dict[str, object], task_id: int | None
    ) -> int | None:
        """Record the task, searched first if its number is unknown (R-REC-2).

        Args:
            request: the running request.
            body: the body of the POST.
            task_id: the number Semaphore gave, if any.

        Returns:
            The task recorded, or None once the request is unknown.
        """
        if task_id is None:
            task_id = await search_task(self, body)
        if task_id is None:
            message = "tâche peut-être créée, introuvable dans Semaphore"
            failure = Failure("dispatch_unconfirmed", {}, message)
            await self.finish(request, Status.UNKNOWN, failure, None)
            return None
        context = self.context
        await context.worker.run(
            record_task, context.worker.connection, request.id, task_id, context.clock()
        )
        subject = Subject(request_id=request.id, agent=request.agent)
        context.journal.emit(
            Event.EXECUTION_DISPATCHED, subject, details={"task_id": task_id}
        )
        return task_id

    async def follow(
        self, request: Request, task_id: int, body: dict[str, object]
    ) -> None:
        """Check the task, then follow it to its end (§6.3, steps 5 and 6).

        Args:
            request: the running request.
            task_id: its task.
            body: the body of the POST, to compare with the task.
        """
        await follow_task(self, request, task_id, body)

    async def write(self, request_id: str, result: dict[str, object]) -> None:
        """Write the result of a running request as it changes.

        Args:
            request_id: the request.
            result: task_id, semaphore_status and warnings.
        """
        context = self.context
        await context.worker.run(
            write_result, context.worker.connection, request_id, result, context.clock()
        )

    async def finish(
        self,
        request: Request,
        end: Status,
        failure: Failure | None,
        result: dict[str, object] | None,
    ) -> None:
        """Write the result, end the request, and say so in the journal.

        Args:
            request: the running request.
            end: done, failed or unknown.
            failure: why it failed or is unknown.
            result: task_id, semaphore_status and warnings, once a task exists.
        """
        context = self.context
        if result is not None:
            await self.write(request.id, result)
        await self.move(request.id, Status.RUNNING, end, failure)
        details: dict[str, object] = {"status": end.value}
        if failure is not None:
            details["code"] = failure.code
        subject = Subject(request_id=request.id, agent=request.agent)
        context.journal.emit(Event.EXECUTION_FINISHED, subject, details=details)
