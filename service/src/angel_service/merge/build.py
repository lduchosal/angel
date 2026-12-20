"""A merge prepared in every repository, then checked as a whole (§7.2)."""

from angel_service.merge.diffs import Shown, pack
from angel_service.merge.entry import MergeEntry
from angel_service.merge.prepare import (
    branch_of,
    check_sizes,
    merge_payload,
    prepare_one,
)
from angel_service.run.prepare import Sources


async def build_merge(
    entry: MergeEntry, agent: str, task: str, sources: Sources
) -> tuple[dict[str, object], bytes]:
    """Prepare each repository in its order, its copy held meanwhile.

    Args:
        entry: the merge asked.
        agent: the agent.
        task: the task: with the prefix of the agent, the branch.
        sources: svn, its working copies and the configuration.

    Returns:
        The payload, and the diffs to freeze with it.
    """
    branch = branch_of(sources.config, agent, task)
    workspace = sources.workspace
    names = [merge.repository.name for merge in entry.merges]
    async with workspace.holding(names):
        prepared = [
            await prepare_one(workspace, merge, branch) for merge in entry.merges
        ]
    check_sizes(sources.config, prepared)
    payload = merge_payload(entry, agent, task, prepared)
    return payload, pack([Shown(item.diff, item.sizes) for item in prepared])
