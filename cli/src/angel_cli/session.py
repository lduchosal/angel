"""What every command shares: configuration, tools, account (specification-cli.md)."""

import dataclasses
import functools
import os
from pathlib import Path

from angel_cli.config import Config, find_root, load
from angel_cli.ken import Ken
from angel_cli.process import Runner
from angel_cli.svn import Svn
from angel_cli.vsix import GitHub


@dataclasses.dataclass
class Session:
    """The context of one command."""

    config: Config
    runner: Runner
    dry_run: bool = False
    no_commit: bool = False

    @classmethod
    def here(cls, *, dry_run: bool = False, no_commit: bool = False) -> "Session":
        """The context of a command run in a meta-repository.

        Args:
            dry_run: show the steps without writing.
            no_commit: change nothing in ``vsix_dir``.

        Returns:
            The session: angel.toml read from the current folder up (R-CLI-5).
        """
        config = load(find_root(Path.cwd()))
        return cls(config, Runner(), dry_run=dry_run, no_commit=no_commit)

    @functools.cached_property
    def svn(self) -> Svn:
        """Svn, non-interactive."""
        return Svn(self.runner)

    @functools.cached_property
    def ken(self) -> Ken:
        """Ken, from the venv or PATH."""
        return Ken(self.runner)

    @functools.cached_property
    def github(self) -> GitHub:
        """GitHub releases, over HTTPS."""
        return GitHub()

    @property
    def agent(self) -> bool:
        """True on an agent's account: ``mcp.token_file`` exists and is readable.

        Only a help: svn rights keep trunk from the agent (R-CLI-19).
        """
        mcp = self.config.mcp
        if mcp is None or not mcp.token_file:
            return False
        path = Path(mcp.token_file).expanduser()
        return path.is_file() and os.access(path, os.R_OK)
