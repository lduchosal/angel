"""Preparations run in the background, one task per request (R-REQ-5, R-REQ-6)."""

import asyncio
import datetime
from collections.abc import Callable

from angel_service.merge.build import build_merge
from angel_service.merge.entry import MergeEntry
from angel_service.refusal import Refusal
from angel_service.run.entry import RunEntry
from angel_service.run.prepare import Sources, build_run
from angel_service.state import Status
from angel_service.storage.records import (
    DuplicatePendingError,
    Failure,
    NotPendingError,
    Request,
)
from angel_service.storage.requests import RequestStore
from angel_service.storage.worker import Worker


class Preparations:
    """Start, find and stop the preparation of each request."""

    def __init__(
        self,
        worker: Worker,
        store: RequestStore,
        sources: Sources,
        clock: Callable[[], datetime.datetime],
        timeout: float | None = None,
    ) -> None:
        """Prepare with these sources, writing through the worker.

        Args:
            worker: the database thread.
            store: the requests, used only on the worker thread.
            sources: Semaphore, svn and the configuration.
            clock: gives the current time.
            timeout: seconds before a preparation is refused; by default
                prepare_timeout_seconds.
        """
        self._worker = worker
        self._store = store
        self._sources = sources
        self._clock = clock
        configured = sources.config.approval.prepare_timeout_seconds
        self._timeout = float(configured if timeout is None else timeout)
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def start(
        self, request: Request, entry: RunEntry | MergeEntry
    ) -> asyncio.Task[None]:
        """Prepare a request just recorded in ``preparing``.

        Args:
            request: the request.
            entry: the action asked, already checked.

        Returns:
            The task; it ends once the request has left ``preparing``.
        """
        task = asyncio.create_task(self._prepare(request, entry))
        self._tasks[request.id] = task
        task.add_done_callback(lambda _done: self._tasks.pop(request.id, None))
        return task

    def running(self, request_id: str) -> asyncio.Task[None] | None:
        """The preparation of a request, if it still runs.

        Args:
            request_id: the request.

        Returns:
            Its task, or None.
        """
        return self._tasks.get(request_id)

    async def stop(self) -> None:
        """Interrupt every preparation; each request ends ``refused``."""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _prepare(self, request: Request, entry: RunEntry | MergeEntry) -> None:
        """Build the payload, then freeze it or refuse the request.

        Whatever happens, even an interruption or an unexpected error, the
        request does not stay in ``preparing``.

        Args:
            request: the request.
            entry: the action asked.
        """
        failure: Failure | None = Failure(
            "interrupted", message="préparation interrompue"
        )
        try:
            payload, diffs = await asyncio.wait_for(
                self._build(request, entry), self._timeout
            )
            failure = await self._freeze(request.id, payload, diffs)
        except TimeoutError:
            seconds = int(self._timeout)
            failure = Failure(
                "prepare_timeout",
                {"seconds": seconds},
                f"préparation de plus de {seconds} s",
            )
        except Refusal as refusal:
            failure = Failure(refusal.code, refusal.details, refusal.message)
        finally:
            if failure is not None:
                await self._refuse(request.id, failure)

    async def _build(
        self, request: Request, entry: RunEntry | MergeEntry
    ) -> tuple[object, bytes | None]:
        """Build the payload of a run, or of a merge with its diffs.

        Args:
            request: the request.
            entry: the action asked.

        Returns:
            The payload, and the diffs of a merge.
        """
        sources = self._sources
        if isinstance(entry, MergeEntry):
            return await build_merge(entry, request.agent, request.task, sources)
        return await build_run(entry, request.agent, request.task, sources), None

    async def _freeze(
        self, request_id: str, payload: object, diffs: bytes | None
    ) -> Failure | None:
        """Move to ``pending`` with its payload, unless a twin already waits.

        Args:
            request_id: the request.
            payload: the payload built.
            diffs: the diffs of a merge.

        Returns:
            None once pending or no longer preparing; the failure of a request
            identical to a pending one (R-REQ-3, ken #1390).
        """
        try:
            await self._worker.run(
                self._store.set_pending, request_id, payload, self._clock(), diffs
            )
        except DuplicatePendingError as twin:
            message = "une demande identique attend déjà la signature"
            return Failure(twin.code, {"existing": twin.existing}, message)
        except NotPendingError:
            return None  # cancelled by the agent meanwhile
        return None

    async def _refuse(self, request_id: str, failure: Failure) -> None:
        """Move to ``refused`` with the failure, if still preparing.

        Args:
            request_id: the request.
            failure: why.
        """
        try:
            await self._worker.run(
                self._store.transition,
                request_id,
                Status.PREPARING,
                Status.REFUSED,
                self._clock(),
                failure,
            )
        except NotPendingError:
            return  # cancelled by the agent meanwhile
