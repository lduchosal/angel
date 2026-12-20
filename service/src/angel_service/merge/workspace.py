"""Working copies of the merges, one per repository (R-MRG-8)."""

import asyncio
import contextlib
import shutil
from collections.abc import AsyncIterator, Iterable
from pathlib import Path

from angel_service.config.model import Repository
from angel_service.sources.svn import Svn, SvnError


class Workspace:
    """The working copies, each used by one preparation or commit at a time."""

    def __init__(self, svn: Svn) -> None:
        """Keep the copies under the folder of svn.

        Args:
            svn: the svn command; its home holds the copies.
        """
        self.svn = svn
        self._locks: dict[str, asyncio.Lock] = {}

    @contextlib.asynccontextmanager
    async def holding(self, names: Iterable[str]) -> AsyncIterator[None]:
        """Hold the copies of these repositories, taken in a fixed order.

        The block runs once every copy is held.

        Args:
            names: the repositories.
        """
        stack = contextlib.AsyncExitStack()
        async with stack:
            for name in sorted(set(names)):
                await stack.enter_async_context(
                    self._locks.setdefault(name, asyncio.Lock())
                )
            yield

    def folder(self, repository: Repository) -> Path:
        """The working copy of a repository.

        Its name is checked by the configuration: no separator, no dot first.

        Args:
            repository: from [[repositories]].

        Returns:
            Its folder.
        """
        return self.svn.home / "work" / repository.name

    async def ready(self, repository: Repository, revision: int) -> Path:
        """A clean copy of trunk at ``revision``; the copy must be held.

        A copy already there is cleaned and updated (R-MRG-8); one that cannot
        be is made again.

        Args:
            repository: from [[repositories]].
            revision: the revision of trunk.

        Returns:
            The folder of the copy.
        """
        folder = self.folder(repository)
        url = f"{repository.url}/{repository.trunk}"
        if folder.exists():
            try:
                await self._clean(folder, url, revision)
            except SvnError:
                await asyncio.to_thread(shutil.rmtree, folder)
            else:
                return folder
        folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        await self.svn.run(
            "checkout",
            "--ignore-externals",
            "-r",
            str(revision),
            "--",
            f"{url}@",
            str(folder),
        )
        return folder

    async def _clean(self, folder: Path, url: str, revision: int) -> None:
        """Undo a previous merge and update to ``revision``.

        Args:
            folder: an existing copy.
            url: the URL of trunk it must be a copy of.
            revision: the revision of trunk.

        Raises:
            SvnError: not a copy of that trunk, or svn failed.
        """
        found = await self.svn.run("info", "--show-item", "url", ".", cwd=folder)
        if found.strip() != url:
            message = "copie de travail d'un autre dépôt"
            raise SvnError(message)
        run = self.svn.run
        await run(
            "cleanup", "--remove-unversioned", "--remove-ignored", ".", cwd=folder
        )
        await run("revert", "-R", "--remove-added", ".", cwd=folder)
        await run(
            "cleanup", "--remove-unversioned", "--remove-ignored", ".", cwd=folder
        )
        await run("update", "--ignore-externals", "-r", str(revision), ".", cwd=folder)
