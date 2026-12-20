"""The freshness check: the payload rebuilt from the sources now (R-UI-6)."""

import dataclasses
import datetime
from collections.abc import Callable

from angel_service.journal import Journal
from angel_service.merge.build import build_merge
from angel_service.merge.entry import read_merge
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


def refused_now(refusal: Refusal) -> Failure:
    """A request the sources would refuse now: it is stale.

    Args:
        refusal: why the payload cannot be built again, other than a source
            that cannot be read (SOURCE_ERRORS).

    Returns:
        ``source_changed`` with the code of the refusal.
    """
    details: dict[str, object] = {"fields": [], "refusal": refusal.code}
    return Failure("source_changed", details, refusal.message)


def difference(request: Request, current: object) -> Failure | None:
    """Compare the payload signed with the one built again now.

    Args:
        request: the request, with its payload.
        current: the payload built from the sources now.

    Returns:
        ``source_changed`` with the fields that differ, or None.
    """
    fields = changed_fields(load_canonical(request.payload or b"null"), current)
    if not fields:
        return None
    message = f"sources modifiées depuis le dépôt : {len(fields)} champ(s)"
    return Failure("source_changed", {"fields": fields}, message)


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
            request: a run or a merge with its payload.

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
        asked = as_dict(load_canonical(submission))
        try:
            current = await self._rebuild(request, asked)
        except Refusal as refusal:
            if refusal.code in SOURCE_ERRORS:
                raise
            return refused_now(refusal)
        return difference(request, current)

    async def _rebuild(
        self, request: Request, asked: dict[str, object]
    ) -> dict[str, object]:
        """The payload built again from the sources, as when deposited.

        Args:
            request: a run or a merge.
            asked: its submission.

        Returns:
            The payload.
        """
        sources, agent, task = self.context.sources, request.agent, request.task
        if request.kind == "merge":
            entry = read_merge(asked.get("merge"), sources.config)
            payload, _diffs = await build_merge(entry, agent, task, sources)
            return payload
        return await build_run(read_entry(asked.get("run")), agent, task, sources)

    async def refresh(self, request: Request) -> None:
        """Move a pending request to ``stale`` if its sources changed (R-UI-6).

        A source that cannot be read leaves the request pending: the check
        is made again before the execution.

        Args:
            request: the request shown or signed.
        """
        if request.status != Status.PENDING:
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
