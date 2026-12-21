"""Where a workitem lives: agent, repositories, branches, folders (§5, R-WRK-2)."""

import dataclasses
import socket
from pathlib import Path

from angel_cli.config import AGENT, WorkSection
from angel_cli.errors import UsageError
from angel_cli.session import Session
from angel_cli.work.mcp import UnreachableError, whoami


def agent_name(session: Session, work: WorkSection) -> str:
    """The name of the agent, used in its branches (R-CLI-9, R-CLI-21).

    Args:
        session: the command's context.
        work: the section ``[work]``.

    Returns:
        The name.

    Raises:
        UsageError: a name that differs from angel-mcp's, none at all, or invalid.
    """
    if session.agent and session.config.mcp is not None:
        try:
            given = whoami(session.config.mcp)
        except UnreachableError:
            given = None
        if given is not None and work.agent and given != work.agent:
            message = f"work.agent vaut {work.agent}, angel-mcp répond {given}"
            raise UsageError(message)
        name = given or work.agent
        if not name:
            message = "angel-mcp ne répond pas et work.agent est vide"
            raise UsageError(message)
    else:
        name = work.agent or socket.gethostname().split(".", 1)[0].lower()
    if AGENT.fullmatch(name) is None:
        message = f"nom d'agent {name!r} : forme attendue {AGENT.pattern}"
        raise UsageError(message)
    return name


@dataclasses.dataclass(frozen=True)
class Repository:
    """One repository of a workitem."""

    name: str
    root: str
    trunk: str
    branch: str
    folder: Path


@dataclasses.dataclass(frozen=True)
class Place:
    """Everything a ``work`` command needs."""

    session: Session
    work: WorkSection
    agent: str

    @classmethod
    def of(cls, session: Session) -> "Place":
        """Read the section ``[work]`` and the agent's name.

        Args:
            session: the command's context.

        Returns:
            The place.
        """
        work = session.config.need(session.config.work, "work")
        return cls(session, work, agent_name(session, work))

    def names(self) -> list[str]:
        """Every repository a workitem may touch.

        Returns:
            ``root_name``, then the externals.
        """
        return [self.work.root_name, *(self.session.config.externals or ())]

    def folder(self, task: str) -> Path:
        """The folder of a workitem.

        Args:
            task: the task.

        Returns:
            ``<directory>/<id>``.
        """
        return self.work.directory / task

    def _top(self, name: str) -> str:
        """The root URL of a repository, read from its working copy (R-WRK-2).

        Args:
            name: ``root_name`` or an external.

        Returns:
            The URL.

        Raises:
            UsageError: unknown name, or not a working copy.
        """
        if name not in self.names():
            message = f"dépôt inconnu : {name} (attendu : {', '.join(self.names())})"
            raise UsageError(message)
        root = self.session.config.root
        copy = root if name == self.work.root_name else root / name
        info = self.session.svn.info(copy)
        top = None if info is None else info.findtext("entry/repository/root")
        if not top:
            message = f"{name} : {copy} n'est pas une copie de travail svn"
            raise UsageError(message)
        return top

    def branches(self, name: str) -> str:
        """The folder of the agent's branches in a repository.

        Args:
            name: ``root_name`` or an external.

        Returns:
            ``<root>/<branches>/<agent>``.
        """
        return f"{self._top(name)}/{self.work.branches}/{self.agent}"

    def repository(self, task: str, name: str) -> Repository:
        """A repository of a workitem.

        Args:
            task: the task.
            name: ``root_name`` or an external.

        Returns:
            The repository.
        """
        top = self._top(name)
        branch = f"{top}/{self.work.branches}/{self.agent}/{task}"
        trunk = f"{top}/{self.work.trunk}"
        return Repository(name, top, trunk, branch, self.folder(task) / name)

    def present(self, task: str) -> list[Repository]:
        """The repositories of a workitem: a folder or a branch exists.

        Args:
            task: the task.

        Returns:
            The repositories, in the order of ``names``.
        """
        found = []
        for name in self.names():
            try:
                repository = self.repository(task, name)
            except UsageError:
                continue
            exists = repository.folder.exists() or repository.folder.is_symlink()
            if exists or self.session.svn.exists(repository.branch):
                found.append(repository)
        return found

    def chosen(self, task: str, names: tuple[str, ...]) -> list[Repository]:
        """The repositories named by ``--repo``, else those present.

        Args:
            task: the task.
            names: the ``--repo`` options.

        Returns:
            The repositories.

        Raises:
            UsageError: none.
        """
        chosen = [self.repository(task, name) for name in names] or self.present(task)
        if not chosen:
            message = f"aucun dépôt pour la tâche #{task}"
            raise UsageError(message)
        return chosen
