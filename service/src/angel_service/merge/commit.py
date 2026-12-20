"""One commit of a merge, and how to find it again in svn log (§7.4, R-REC-3)."""

import asyncio
import time
from pathlib import Path

from angel_service.config.model import Repository
from angel_service.merge.status import parse_xml
from angel_service.sources.svn import Answer, Svn, SvnError

# The commit is refused because trunk changed (R-MRG-11).
TRUNK_MOVED = frozenset({"E155011", "E160028"})
# svn log from a revision after HEAD: nothing was committed since.
NO_SUCH_REVISION = frozenset({"E160006", "E195012"})


def commit_message(
    payload: dict[str, object],
    part: dict[str, object],
    request_id: str,
    approved_by: str,
) -> str:
    """The message of the commit, with the lines of the service (§7.4).

    The agent cannot write them: no line of its message starts with
    ``Angel-`` (§7.1).

    Args:
        payload: the merge signed.
        part: the repository committed, in ``merges``.
        request_id: the request.
        approved_by: who signed.

    Returns:
        The message.
    """
    lines = [
        f"Angel-Request: {request_id}",
        f"Angel-Agent: {payload.get('agent')}",
        f"Angel-Task: {payload.get('task')}",
        f"Angel-Source: {part.get('branch')}@{part.get('branch_revision')}",
        f"Angel-Approved-By: {approved_by}",
    ]
    return f"{payload.get('message')}\n\n" + "\n".join(lines) + "\n"


async def commit(svn: Svn, folder: Path, message: str, request_id: str) -> Answer:
    """Commit the copy, its message given in a file of the service.

    Args:
        svn: the svn command.
        folder: the working copy, merged.
        message: the message of the commit.
        request_id: the request, to name the file.

    Returns:
        How svn ended; its output is never read for the revision.
    """
    folder_of_messages = svn.home / "messages"
    folder_of_messages.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder_of_messages / f"{request_id}.txt"
    path.write_text(message, encoding="utf-8")
    try:  # svn not started or timed out: SvnError, the commit is unknown
        answer = await svn.call(
            "commit", "--file", str(path), "--encoding", "UTF-8", ".", cwd=folder
        )
    finally:
        path.unlink(missing_ok=True)
    return answer


async def find_commit(
    svn: Svn, repository: Repository, after: int, request_id: str
) -> int | None:
    """The revision of trunk whose message holds ``Angel-Request: <id>``.

    Args:
        svn: the svn command.
        repository: from [[repositories]].
        after: trunk_revision of the payload: the commit is after it.
        request_id: the request.

    Returns:
        The revision, or None.

    Raises:
        SvnError: svn failed otherwise.
    """
    url = f"{repository.url}/{repository.trunk}@"
    try:
        output = await svn.run_bytes(
            "log", "--xml", "-r", f"{after + 1}:HEAD", "--", url
        )
    except SvnError as error:
        if error.codes & NO_SUCH_REVISION:
            return None
        raise
    wanted = f"Angel-Request: {request_id}"
    for entry in parse_xml(output).iter("logentry"):
        lines = (entry.findtext("msg") or "").splitlines()
        if wanted in lines:
            return int(entry.get("revision", "0"))
    return None


async def search_commit(
    svn: Svn, repository: Repository, after: int, request_id: str, seconds: float
) -> int | None:
    """Look for the commit for ``seconds`` at most (R-REC-3).

    Args:
        svn: the svn command.
        repository: from [[repositories]].
        after: trunk_revision of the payload.
        request_id: the request.
        seconds: how long to look.

    Returns:
        The revision, or None once the time is over.
    """
    deadline = time.monotonic() + seconds
    while True:
        try:
            found = await find_commit(svn, repository, after, request_id)
        except SvnError:
            found = None
        if found is not None or time.monotonic() >= deadline:
            return found
        await asyncio.sleep(min(1.0, seconds))
