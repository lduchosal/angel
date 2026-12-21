"""``work list``: the workitems of the agent (§5.5, R-WRK-18)."""

import dataclasses
import json
import re

import click

from angel_cli.errors import CliError
from angel_cli.svn import peg
from angel_cli.work.mcp import UnreachableError, requests
from angel_cli.work.place import Place, Repository

TASK = re.compile(r"[0-9]{1,10}", re.ASCII)
UNKNOWN = "inconnu"


@dataclasses.dataclass(frozen=True)
class RepositoryState:
    """One repository of a workitem."""

    repo: str
    local: int
    unmerged: int | str


@dataclasses.dataclass(frozen=True)
class Item:
    """One workitem."""

    task: str
    status: str
    repositories: list[RepositoryState]
    requests: list[str] | str

    def line(self) -> str:
        """The workitem on one line.

        Returns:
            The text.
        """
        repositories = ", ".join(
            f"{r.repo} ({r.local} locale(s), {r.unmerged} non fusionnée(s))"
            for r in self.repositories
        )
        shown = self.requests
        requested = shown if isinstance(shown, str) else ", ".join(shown) or "aucune"
        return f"#{self.task} {self.status} : {repositories} ; demandes : {requested}"


def _tasks(place: Place) -> list[str]:
    """Tasks with a folder or a branch of the agent.

    Args:
        place: the workitem's place.

    Returns:
        Their identifiers, in order.
    """
    found: set[str] = set()
    directory = place.work.directory
    if directory.is_dir():
        found |= {p.name for p in directory.iterdir() if TASK.fullmatch(p.name)}
    for name in place.names():
        try:
            branches = place.branches(name)
        except CliError:
            continue
        listing = place.session.svn.call("list", "--", peg(branches), check=False)
        names = (line.rstrip("/") for line in listing.stdout.splitlines())
        found |= {name for name in names if TASK.fullmatch(name)}
    return sorted(found, key=int)


def _requests(place: Place) -> dict[str, list[str]] | None:
    """The requests of the agent, by task; None when angel-mcp is unknown.

    Args:
        place: the workitem's place.

    Returns:
        ``kind:status`` by task.
    """
    if place.session.config.mcp is None:
        return None
    try:
        items = requests(place.session.config.mcp)
    except UnreachableError:
        return None
    found: dict[str, list[str]] = {}
    for item in items:
        shown = f"{item.get('kind')}:{item.get('status')}"
        found.setdefault(str(item.get("task")), []).append(shown)
    return found


def _state(place: Place, repository: Repository) -> RepositoryState:
    """Local changes and unmerged revisions of one repository.

    Args:
        place: the workitem's place.
        repository: the repository.

    Returns:
        Its state.
    """
    svn = place.session.svn
    folder = repository.folder
    local = 0
    if folder.is_dir() and not folder.is_symlink():
        local = sum(c.item != "unversioned" for c in svn.status(folder))
    eligible = svn.call(
        "mergeinfo",
        "--show-revs",
        "eligible",
        "--",
        peg(repository.branch),
        peg(repository.trunk),
        check=False,
    )
    unmerged = len(eligible.stdout.split()) if eligible.returncode == 0 else UNKNOWN
    return RepositoryState(repository.name, local, unmerged)


def _item(place: Place, task: str, known: dict[str, list[str]] | None) -> Item:
    """One workitem: task, repositories, local changes, unmerged revisions, requests.

    Args:
        place: the workitem's place.
        task: the task.
        known: the requests by task, or None.

    Returns:
        The workitem.
    """
    try:
        status = str(place.session.ken.show(task).get("status") or UNKNOWN)
    except CliError:
        status = UNKNOWN
    states = [_state(place, repository) for repository in place.present(task)]
    return Item(task, status, states, UNKNOWN if known is None else known.get(task, []))


def run_list(place: Place, *, as_json: bool) -> None:
    """Show the workitems; without angel-mcp, the requests are « inconnu ».

    Args:
        place: the workitem's place.
        as_json: one JSON document instead of lines.
    """
    known = _requests(place)
    items = [_item(place, task, known) for task in _tasks(place)]
    if as_json:
        shown = [dataclasses.asdict(item) for item in items]
        click.echo(json.dumps(shown, ensure_ascii=False, indent=2))
        return
    for item in items:
        click.echo(item.line())
    if not items:
        click.echo("aucun workitem")
