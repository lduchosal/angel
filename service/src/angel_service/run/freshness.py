"""The freshness check: the payload rebuilt from the sources now (R-UI-6)."""

import dataclasses
import datetime
from collections.abc import Callable

from angel_service.journal import Journal
from angel_service.refusal import Refusal
from angel_service.run.entry import read_entry
from angel_service.run.prepare import Sources, build_run
from angel_service.run.task import changed_fields
from angel_service.signature.canonical import load_canonical
from angel_service.state import Status
from angel_service.storage.records import Failure, NotPendingError, Request
from angel_service.storage.requests import RequestStore
from angel_service.storage.runs import read_submission
from angel_service.storage.worker import Worker
from angel_service.web.display import as_dict

SOURCE_ERRORS = frozenset({"svn_error", "semaphore_error"})


@dataclasses.dataclass(frozen=True)
class RunContext:
    """The database, the sources and the journal of the executions."""

    worker: Worker
    store: RequestStore
    sources: Sources
    journal: Journal
    clock: Callable[[], datetime.datetime]


class Freshness:
    """Rebuild the payload of a request from its sources and compare (R-UI-6)."""

    def __init__(self, context: RunContext) -> None:
        """Check with these sources.

        Args:
            context: database, sources, journal and clock.
        """
        self.context = context

    async def changes(self, request: Request) -> Failure | None:
        """What changed in the sources since the payload was frozen.

        Args:
            request: a run with its payload.

        Returns:
            ``source_changed`` with the fields that differ, or None.

        Raises:
            Refusal: svn or Semaphore cannot be read (svn_error,
                semaphore_error).
        """
        context = self.context
        submission = await context.worker.run(
            read_submission, context.worker.connection, request.id
        )
        entry = read_entry(as_dict(load_canonical(submission)).get("run"))
        try:
            current = await build_run(
                entry, request.agent, request.task, context.sources
            )
        except Refusal as refusal:
            if refusal.code in SOURCE_ERRORS:
                raise
            details: dict[str, object] = {"fields": [], "refusal": refusal.code}
            return Failure("source_changed", details, refusal.message)
        fields = changed_fields(load_canonical(request.payload or b"null"), current)
        if not fields:
            return None
        message = f"sources modifiées depuis le dépôt : {len(fields)} champ(s)"
        return Failure("source_changed", {"fields": fields}, message)

    async def refresh(self, request: Request) -> None:
        """Move a pending run to ``stale`` if its sources changed (R-UI-6).

        A source that cannot be read leaves the request pending: the check
        is made again before the execution.

        Args:
            request: the request shown or signed.
        """
        if request.kind != "run" or request.status != Status.PENDING:
            return
        try:
            failure = await self.changes(request)
        except Refusal:
            return
        if failure is None:
            return
        context = self.context
        try:
            await context.worker.run(
                context.store.transition,
                request.id,
                Status.PENDING,
                Status.STALE,
                context.clock(),
                failure,
            )
        except NotPendingError:
            return  # decided, cancelled or expired meanwhile
