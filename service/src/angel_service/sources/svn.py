"""The svn command, run without a shell (§3.1, R-MRG-3, R-MRG-4)."""

import asyncio
import dataclasses
import os
import re
from pathlib import Path

from angel_service.config.model import Repository, SvnConfig
from angel_service.refusal import Refusal

# Codes of svn errors and warnings, as "E155011" or "W170000"; read from its
# errors, which are never shown since they may hold local paths (R-API-5).
ERROR_CODE = re.compile(r"\b[EW]\d{6}\b", re.ASCII)


class SvnError(Refusal):
    """Svn failed, timed out, or answered something unexpected."""

    def __init__(self, message: str, codes: frozenset[str] = frozenset()) -> None:
        """Code svn_error, without local path or output (R-API-5).

        Args:
            message: what failed.
            codes: the svn codes read, such as ``E155011``.
        """
        super().__init__(code="svn_error", message=message)
        self.codes = codes


@dataclasses.dataclass(frozen=True)
class Answer:
    """What svn wrote and how it ended."""

    returncode: int
    output: bytes
    codes: frozenset[str]


class Svn:
    """The svn command of [svn], with a folder of its own."""

    def __init__(self, config: SvnConfig, home: Path) -> None:
        """Keep the configuration.

        Args:
            config: section [svn].
            home: a folder of the service: svn's configuration and the
                working copies live under it.
        """
        self._config = config
        self.home = home

    def _environment(self) -> dict[str, str]:
        """The environment of svn: its ssh command, UTF-8 (R-MRG-3).

        Returns:
            The variables.
        """
        environment = {"SVN_SSH": self._config.ssh_command, "LC_ALL": "C.UTF-8"}
        for name in ("HOME", "PATH"):
            if name in os.environ:
                environment[name] = os.environ[name]
        return environment

    def _command(self, arguments: tuple[str, ...]) -> list[str]:
        """The command line: never interactive, svn's configuration apart.

        Args:
            arguments: the subcommand and its arguments.

        Returns:
            The program and its arguments, given as a list, never to a shell.
        """
        config_dir = self.home / "config"
        config_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        return [
            str(self._config.binary),
            "--non-interactive",
            "--config-dir",
            str(config_dir),
            *arguments,
        ]

    async def call(self, *arguments: str, cwd: Path | None = None) -> Answer:
        """Run svn and keep its output, whatever its exit code.

        Args:
            arguments: the subcommand and its arguments.
            cwd: the folder it runs from, for paths relative to "." (R-MRG-4).

        Returns:
            The exit code, the output and the codes of its errors.

        Raises:
            SvnError: svn could not start, or timed out.
        """
        try:
            # The configuration folder is made here: failing to, svn cannot start.
            process = await asyncio.create_subprocess_exec(
                *self._command(arguments),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._environment(),
                cwd=cwd,
            )
        except OSError:
            message = "svn ne peut pas être lancé"
            raise SvnError(message) from None
        try:
            output, errors = await asyncio.wait_for(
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
        codes = frozenset(ERROR_CODE.findall(errors.decode("utf-8", "replace")))
        return Answer(process.returncode or 0, output, codes)

    async def run_bytes(self, *arguments: str, cwd: Path | None = None) -> bytes:
        """Run svn and return its output, exactly as written.

        Args:
            arguments: the subcommand and its arguments.
            cwd: the folder it runs from.

        Returns:
            The output.

        Raises:
            SvnError: svn could not start, failed, or timed out.
        """
        answer = await self.call(*arguments, cwd=cwd)
        if answer.returncode != 0:
            message = f"svn {arguments[0]} a échoué"
            raise SvnError(message, answer.codes)
        return answer.output

    async def run(self, *arguments: str, cwd: Path | None = None) -> str:
        """Run svn non-interactively and return its standard output.

        Args:
            arguments: the subcommand and its arguments.
            cwd: the folder it runs from.

        Returns:
            The output, decoded as UTF-8.
        """
        output = await self.run_bytes(*arguments, cwd=cwd)
        return output.decode("utf-8", errors="replace")

    async def last_changed_revision(self, repository: Repository) -> int:
        """The last revision that changed the trunk of a repository.

        Args:
            repository: from [[repositories]].

        Returns:
            The revision.
        """
        return await self.changed_revision(f"{repository.url}/{repository.trunk}")

    async def changed_revision(self, url: str) -> int:
        """The last revision that changed a path of a repository.

        Args:
            url: the path, as a URL.

        Returns:
            The revision.

        Raises:
            SvnError: svn failed or did not answer a number.
        """
        output = await self.run("info", "--show-item", "last-changed-revision", url)
        text = output.strip()
        if not text.isdigit():
            message = "svn info : révision illisible"
            raise SvnError(message)
        return int(text)
