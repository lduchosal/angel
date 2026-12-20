"""Execution of a signed merge (§7.4), and its resumption (R-REC-1, R-REC-3)."""

from typing import TYPE_CHECKING

from angel_service.config.model import Repository
from angel_service.journal import Event, Subject
from angel_service.merge.commit import (
    TRUNK_MOVED,
    commit,
    commit_message,
    search_commit,
)
from angel_service.merge.entry import MergeEntry, read_merge
from angel_service.merge.prepare import (
    Prepared,
    branch_of,
    check_sizes,
    merge_payload,
    prepare_one,
)
from angel_service.refusal import Refusal
from angel_service.run.freshness import SOURCE_ERRORS, difference, refused_now
from angel_service.signature.canonical import load_canonical
from angel_service.sources.svn import SvnError
from angel_service.state import Status
from angel_service.storage.records import Failure, Request
from angel_service.storage.runs import read_submission
from angel_service.web.display import as_dict, as_list

if TYPE_CHECKING:
    from angel_service.run.execute import Runs

COMMITTED = "committed"
FAILED = "failed"
NOT_ATTEMPTED = "not_attempted"
STARTED = "started"
UNKNOWN = "unknown"
UNCONFIRMED = Failure(
    "commit_unconfirmed", {}, "commit peut-être fait, introuvable dans svn log"
)


async def execute_merge(runs: "Runs", request: Request) -> None:
    """Prepare every repository again, then commit them in order (§7.4).

    The working copies are held from the preparation to the last commit.

    Args:
        runs: the executions.
        request: an approved merge.
    """
    context = runs.context
    worker = context.worker
    submission = await worker.run(read_submission, worker.connection, request.id)
    try:
        asked = as_dict(load_canonical(submission)).get("merge")
        entry = read_merge(asked, context.sources.config)
    except Refusal as refusal:  # a repository no longer configured
        await runs.move(request.id, Status.APPROVED, Status.STALE, refused_now(refusal))
        return
    names = [merge.repository.name for merge in entry.merges]
    async with context.sources.workspace.holding(names):
        prepared = await _prepared_again(runs, request, entry)
        if prepared is not None:
            await runs.move(request.id, Status.APPROVED, Status.RUNNING, None)
            await _commit_all(runs, request, entry, prepared)


async def _prepared_again(
    runs: "Runs", request: Request, entry: MergeEntry
) -> list[Prepared] | None:
    """Step 1: the same payload from the sources now, or nothing is done.

    Args:
        runs: the executions.
        request: an approved merge.
        entry: the merge asked.

    Returns:
        Each repository merged in its copy; None once the request is stale
        or failed.
    """
    sources = runs.context.sources
    agent, task = request.agent, request.task
    branch = branch_of(sources.config, agent, task)
    try:
        prepared = [
            await prepare_one(sources.workspace, merge, branch)
            for merge in entry.merges
        ]
        check_sizes(sources.config, prepared)
        stale = difference(request, merge_payload(entry, agent, task, prepared))
    except Refusal as refusal:
        if refusal.code in SOURCE_ERRORS:
            failure = Failure(refusal.code, refusal.details, refusal.message)
            await runs.move(request.id, Status.APPROVED, Status.FAILED, failure)
            return None
        stale = refused_now(refusal)
    if stale is not None:
        await runs.move(request.id, Status.APPROVED, Status.STALE, stale)
        return None
    return prepared


async def _commit_all(
    runs: "Runs", request: Request, entry: MergeEntry, prepared: list[Prepared]
) -> None:
    """Steps 3 and 4: commit each repository, stop at the first failure.

    Args:
        runs: the executions.
        request: the running merge.
        entry: the merge asked, for the repositories.
        prepared: each repository merged in its copy.
    """
    signed = as_dict(load_canonical(request.payload or b"null"))
    states: list[dict[str, object]] = [
        {"repo": merge.repository.name, "status": NOT_ATTEMPTED, "revision": None}
        for merge in entry.merges
    ]
    for index, (merge, item) in enumerate(zip(entry.merges, prepared, strict=True)):
        if runs.stopping:  # R-REC-5: no commit begins once the service stops
            return
        states[index]["status"] = STARTED
        await runs.write(request.id, {"commits": states})
        subject = Subject(request_id=request.id, agent=request.agent)
        details: dict[str, object] = {"repo": merge.repository.name}
        runs.context.journal.emit(Event.EXECUTION_DISPATCHED, subject, details=details)
        message = commit_message(
            signed, item.part, request.id, request.decided_by or ""
        )
        runs.committing.add(request.id)
        try:
            status, revision, failure = await _commit_one(
                runs, request, merge.repository, item, message
            )
        finally:
            runs.committing.discard(request.id)
        states[index] |= {"status": status, "revision": revision}
        if failure is not None:
            end = Status.UNKNOWN if status == UNKNOWN else Status.FAILED
            await runs.finish(request, end, failure, {"commits": states})
            return
    await runs.finish(request, Status.DONE, None, {"commits": states})


async def _commit_one(
    runs: "Runs",
    request: Request,
    repository: Repository,
    item: Prepared,
    message: str,
) -> tuple[str, int | None, Failure | None]:
    """Commit one copy; read its revision in svn log, never in its output.

    Args:
        runs: the executions.
        request: the running merge.
        repository: the repository.
        item: its copy, merged.
        message: the message of the commit.

    Returns:
        committed with its revision, failed or unknown with the failure.
    """
    svn = runs.context.sources.svn
    after = int(str(item.part["trunk_revision"]))
    try:
        answer = await commit(svn, item.folder, message, request.id)
    except SvnError:  # no answer: it may have committed
        answer = None
    refused = answer is not None and answer.returncode != 0
    if answer is not None and refused and answer.codes & TRUNK_MOVED:
        text = f"{repository.name} : trunk a changé depuis la vérification"
        return FAILED, None, Failure("trunk_moved", {"repo": repository.name}, text)
    # svn said it failed: look once, in case it did not.
    seconds = 0.0 if refused else runs.timing.search
    revision = await search_commit(svn, repository, after, request.id, seconds)
    if revision is not None:
        return COMMITTED, revision, None
    if refused:
        text = f"{repository.name} : commit refusé par svn"
        return FAILED, None, Failure("svn_error", {"repo": repository.name}, text)
    return UNKNOWN, None, UNCONFIRMED


async def resume_merge(runs: "Runs", request: Request) -> None:
    """Find each commit begun before a stop; never commit again (R-REC-3).

    Args:
        runs: the executions.
        request: a running merge.
    """
    signed = as_dict(load_canonical(request.payload or b"null"))
    parts = [as_dict(part) for part in as_list(signed.get("merges"))]
    recorded = as_list(as_dict(request.result).get("commits"))
    states = [dict(as_dict(state)) for state in recorded] or [
        {"repo": part.get("repo"), "status": NOT_ATTEMPTED, "revision": None}
        for part in parts
    ]
    for state, part in zip(states, parts, strict=True):
        if state["status"] == COMMITTED:
            continue
        if state["status"] != STARTED:
            text = f"service arrêté avant le commit de {part.get('repo')}"
            failure = Failure("interrupted", {"repo": part.get("repo")}, text)
            await runs.finish(request, Status.FAILED, failure, {"commits": states})
            return
        revision = await _search(runs, request, part)
        if revision is None:
            state["status"] = UNKNOWN
            await runs.finish(request, Status.UNKNOWN, UNCONFIRMED, {"commits": states})
            return
        state |= {"status": COMMITTED, "revision": revision}
        await runs.write(request.id, {"commits": states})
    await runs.finish(request, Status.DONE, None, {"commits": states})


async def _search(
    runs: "Runs", request: Request, part: dict[str, object]
) -> int | None:
    """The commit of one repository, searched for 60 s (R-REC-3).

    Args:
        runs: the executions.
        request: the running merge.
        part: the repository in the payload.

    Returns:
        Its revision, or None.
    """
    config = runs.context.sources.config
    found = [item for item in config.repositories if item.name == part.get("repo")]
    if not found:
        return None
    after = int(str(part.get("trunk_revision")))
    svn = runs.context.sources.svn
    return await search_commit(svn, found[0], after, request.id, runs.timing.search)
