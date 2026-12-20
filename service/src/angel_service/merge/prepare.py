"""Preparation of a merge: from the agent's entry to the payload (§7.2, §7.3)."""

import asyncio
import dataclasses
import hashlib
from pathlib import Path

from angel_service.config import Config
from angel_service.merge.entry import Merge, MergeEntry
from angel_service.merge.files import list_files
from angel_service.merge.status import (
    Change,
    DiffFacts,
    check_states,
    copy_sources,
    parse_diff,
    parse_status,
)
from angel_service.merge.workspace import Workspace
from angel_service.refusal import Refusal
from angel_service.sources.svn import SvnError

MERGEINFO = "svn:mergeinfo"
# svn info on a URL that does not exist.
MISSING = frozenset({"W170000", "E170000", "E160013"})


@dataclasses.dataclass(frozen=True)
class Prepared:
    """One repository merged: its part of the payload, and what the page shows."""

    part: dict[str, object]
    files: list[dict[str, object]]
    diff: bytes
    sizes: list[int | None]
    folder: Path


def branch_of(config: Config, agent: str, task: str) -> str:
    """The branch of a task: the prefix of its agent, then the task (R-MRG-1).

    Args:
        config: the configuration.
        agent: the agent, configured.
        task: the task.

    Returns:
        The path of the branch in its repository.
    """
    prefix = next(item.branch_prefix for item in config.agents if item.name == agent)
    return f"{prefix}{task}"


async def _branch_revision(workspace: Workspace, url: str, expected: int) -> int:
    """The last revision of the branch, which the agent must have given.

    Args:
        workspace: the copies and svn.
        url: the URL of the branch.
        expected: the revision given by the agent.

    Returns:
        The revision.

    Raises:
        Refusal: no such branch (branch_not_found), or another revision
            (branch_moved, R-MRG-2).
        SvnError: svn failed otherwise.
    """
    try:
        revision = await workspace.svn.changed_revision(f"{url}@")
    except SvnError as error:
        if error.codes & MISSING:
            message = "branche introuvable"
            raise Refusal(code="branch_not_found", message=message) from None
        raise
    if revision != expected:
        message = f"la branche est à r{revision}, pas à r{expected}"
        details: dict[str, object] = {"revision": revision}
        raise Refusal(code="branch_moved", message=message, details=details)
    return revision


def _conflicts(changes: list[Change], repo: str) -> None:
    """Refuse a conflict of text, property or tree; never resolve it.

    Args:
        changes: the paths touched.
        repo: the repository, for the details.

    Raises:
        Refusal: merge_conflict with the paths (R-MRG-5).
    """
    conflicts = sorted(change.path for change in changes if change.conflicted)
    if conflicts:
        details: dict[str, object] = {"repo": repo, "paths": conflicts}
        message = f"conflit dans {len(conflicts)} chemin(s)"
        raise Refusal(code="merge_conflict", message=message, details=details)


def _something(changes: list[Change], facts: DiffFacts, repo: str) -> None:
    """Refuse a merge that would change only svn:mergeinfo.

    Args:
        changes: the paths touched.
        facts: the changed properties.
        repo: the repository, for the details.

    Raises:
        Refusal: nothing_to_merge (R-MRG-6).
    """
    for change in changes:
        if change.item != "normal":
            return
        if facts.properties.get(change.path, set()) - {MERGEINFO}:
            return
    message = "rien à fusionner : seul svn:mergeinfo changerait"
    raise Refusal(code="nothing_to_merge", message=message, details={"repo": repo})


async def _merged(
    workspace: Workspace, folder: Path, source: str, repo: str
) -> list[Change]:
    """Merge the branch in the copy and read what changed.

    Args:
        workspace: the copies and svn.
        folder: the copy of trunk.
        source: the branch, as ``URL@revision``.
        repo: the repository, for the details.

    Returns:
        The paths touched.

    Raises:
        SvnError: svn merge failed for another reason than a conflict.
    """
    svn = workspace.svn
    merged = await svn.call(
        "merge", "--accept", "postpone", "--", source, ".", cwd=folder
    )
    status = await svn.run_bytes(
        "status", "--ignore-externals", "--verbose", "--xml", ".", cwd=folder
    )
    changes = parse_status(status)
    _conflicts(changes, repo)
    check_states(changes)
    if merged.returncode != 0:
        message = "svn merge a échoué"
        raise SvnError(message, merged.codes)
    return changes


async def prepare_one(workspace: Workspace, merge: Merge, branch: str) -> Prepared:
    """Merge one branch in its copy of trunk; the copy must be held (§7.2).

    Args:
        workspace: the copies and svn.
        merge: the repository and the revision of the branch.
        branch: the path of the branch.

    Returns:
        The part of the payload, its files, the diff and the file sizes.
    """
    repository, svn = merge.repository, workspace.svn
    branch_url = f"{repository.url}/{branch}"
    branch_revision = await _branch_revision(workspace, branch_url, merge.revision)
    trunk_revision = await svn.last_changed_revision(repository)
    folder = await workspace.ready(repository, trunk_revision)
    source = f"{branch_url}@{branch_revision}"
    changes = await _merged(workspace, folder, source, repository.name)
    diff = await svn.run_bytes(
        "diff", "--internal-diff", "--show-copies-as-adds", ".", cwd=folder
    )
    facts = parse_diff(diff)
    _something(changes, facts, repository.name)
    copied = [
        f"{change.path}@"
        for change in changes
        if change.copied and not change.within_copy
    ]
    info = b"<info/>"
    if copied:
        info = await svn.run_bytes("info", "--xml", "--", *copied, cwd=folder)
    copies = copy_sources(info)
    files, sizes = await asyncio.to_thread(list_files, folder, changes, facts, copies)
    part: dict[str, object] = {
        "repo": repository.name,
        "branch": branch,
        "branch_revision": branch_revision,
        "trunk_revision": trunk_revision,
        "diff_sha256": hashlib.sha256(diff).hexdigest(),
        "files": files,
    }
    return Prepared(part, files, diff, sizes, folder)


def check_sizes(config: Config, prepared: list[Prepared]) -> None:
    """Refuse a diff too large to be read (R-MRG-7); never truncate it.

    Args:
        config: the configuration, for max_diff_bytes and max_changed_files.
        prepared: every repository of the merge.

    Raises:
        Refusal: diff_too_large.
    """
    size = sum(len(item.diff) for item in prepared)
    files = sum(len(item.files) for item in prepared)
    limits = config.svn
    if size > limits.max_diff_bytes or files > limits.max_changed_files:
        details: dict[str, object] = {"bytes": size, "files": files}
        message = (
            f"diff de {size} octets et {files} chemins : trop grand pour être relu"
        )
        raise Refusal(code="diff_too_large", message=message, details=details)


def merge_payload(
    entry: MergeEntry, agent: str, task: str, prepared: list[Prepared]
) -> dict[str, object]:
    """The payload of a merge (§7.3).

    Args:
        entry: the merge asked.
        agent: the agent.
        task: the task.
        prepared: every repository, in the order asked.

    Returns:
        The payload.
    """
    return {
        "version": 1,
        "kind": "merge",
        "agent": agent,
        "task": task,
        "message": entry.message,
        "merges": [item.part for item in prepared],
    }
