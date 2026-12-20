"""The svn command, run without a shell (§3.1)."""

import asyncio
import os

from angel_service.config.model import Repository, SvnConfig
from angel_service.refusal import Refusal


class SvnError(Refusal):
    """Svn failed, timed out, or answered something unexpected."""

    def __init__(self, message: str) -> None:
        """Code svn_error, without local path or output (R-API-5).

        Args:
            message: what failed.
        """
        super().__init__(code="svn_error", message=message)


class Svn:
    """The svn command of [svn]."""

    def __init__(self, config: SvnConfig) -> None:
        """Keep the configuration.

        Args:
            config: section [svn].
        """
        self._config = config

    def _environment(self) -> dict[str, str]:
        """The environment of svn: its ssh command, messages in English.

        Returns:
            The variables.
        """
        environment = {"SVN_SSH": self._config.ssh_command, "LC_ALL": "C"}
        for name in ("HOME", "PATH"):
            if name in os.environ:
                environment[name] = os.environ[name]
        return environment

    async def run(self, *arguments: str) -> str:
        """Run svn non-interactively and return its standard output.

        Args:
            arguments: the subcommand and its arguments.

        Returns:
            The output, decoded as UTF-8.

        Raises:
            SvnError: svn could not start, failed, or timed out.
        """
        command = [str(self._config.binary), "--non-interactive", *arguments]
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._environment(),
            )
        except OSError:
            message = "svn ne peut pas être lancé"
            raise SvnError(message) from None
        try:
            output, _errors = await asyncio.wait_for(
                process.communicate(), self._config.timeout_seconds
            )
        except TimeoutError:
            message = f"svn {arguments[0]} : délai dépassé"
            raise SvnError(message) from None
        finally:
            # Timed out, or the preparation was cancelled: svn must not outlive it.
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0:
            message = f"svn {arguments[0]} a échoué"
            raise SvnError(message)
        return output.decode("utf-8", errors="replace")

    async def last_changed_revision(self, repository: Repository) -> int:
        """The last revision that changed the trunk of a repository.

        Args:
            repository: from [[repositories]].

        Returns:
            The revision.

        Raises:
            SvnError: svn failed or did not answer a number.
        """
        url = f"{repository.url}/{repository.trunk}"
        output = await self.run("info", "--show-item", "last-changed-revision", url)
        text = output.strip()
        if not text.isdigit():
            message = "svn info : révision illisible"
            raise SvnError(message)
        return int(text)
