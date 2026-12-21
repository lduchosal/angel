"""Running the tools: svn, ken, semacli and others (specification-cli.md §4)."""

import asyncio
import dataclasses
import os
import shlex
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import click

from angel_cli.errors import StepError

_COLORS = {"ok": "green", "warn": "yellow", "error": "red", "command": "cyan"}


def colored(text: str, kind: str, *, stream: object = None) -> str:
    """Color a text on a terminal only, never when NO_COLOR is set (R-CLI-15).

    Args:
        text: the text.
        kind: ok, warn, error or command.
        stream: where it goes; standard output by default.

    Returns:
        The text, colored or not.
    """
    target = sys.stdout if stream is None else stream
    tty = getattr(target, "isatty", bool)()
    if not tty or "NO_COLOR" in os.environ:
        return text
    return click.style(text, fg=_COLORS[kind])


def error(message: str) -> None:
    """Show an error on standard error.

    Args:
        message: in French.
    """
    click.echo(colored(message, "error", stream=sys.stderr), err=True)


@dataclasses.dataclass(frozen=True)
class Result:
    """What a command gave back."""

    returncode: int
    stdout: str
    stderr: str


class Runner:
    """Starts commands with a list of arguments, never through a shell."""

    def __init__(
        self,
        echo: Callable[[str], None] = click.echo,
        env: Mapping[str, str] | None = None,
    ) -> None:
        """Keep where commands are shown, and their added variables.

        Args:
            echo: shows a line to the user.
            env: variables added to the environment of every command.
        """
        self.echo = echo
        self.env = dict(env or {})

    @staticmethod
    def tool(name: str) -> str:
        """Find a tool: first in the venv of the CLI, then in PATH (R-CLI-11).

        Args:
            name: such as ``ken``.

        Returns:
            Its path.

        Raises:
            StepError: not found.
        """
        local = Path(sys.executable).parent / name
        if local.is_file() and os.access(local, os.X_OK):
            return str(local)
        found = shutil.which(name)
        if found is None:
            message = f"{name} introuvable, ni dans le venv d'angel ni dans le PATH"
            raise StepError(message)
        return found

    def run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        show: bool = False,
        check: bool = True,
    ) -> Result:
        """Run a command and read its output.

        Args:
            args: the program, by name, then its arguments.
            cwd: the folder it runs in.
            show: print it first, after ``$`` (R-CLI-10), as it changes something.
            check: raise when it fails.

        Returns:
            Its exit code and output.

        Raises:
            StepError: it could not start, or failed with ``check``.
        """
        if show:
            self.echo(colored(f"$ {shlex.join(args)}", "command"))
        command = [self.tool(args[0]), *args[1:]]
        try:
            code, out, err = asyncio.run(_spawn(command, cwd, self.env))
        except OSError as exc:
            message = f"{args[0]} n'a pas pu démarrer : {exc.strerror}"
            raise StepError(message) from None
        result = Result(code, _text(out), _text(err))
        if check and result.returncode != 0:
            last = result.stderr.strip().splitlines()[-1:] or [""]
            message = f"{args[0]} a échoué (code {result.returncode}) {last[0]}".strip()
            raise StepError(message)
        return result


async def _spawn(
    command: list[str], cwd: Path | None, env: Mapping[str, str]
) -> tuple[int, bytes, bytes]:
    """Start a program without shell, and wait for it.

    Args:
        command: its path, then its arguments.
        cwd: the folder it runs in.
        env: variables added to the environment.

    Returns:
        Its exit code, standard output and standard error.
    """
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        env={**os.environ, **env},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await process.communicate()
    return process.returncode or 0, out, err


def _text(output: bytes) -> str:
    """Decode an output, replacing what is not UTF-8.

    Args:
        output: the bytes read.

    Returns:
        The text.
    """
    return output.decode("utf-8", errors="replace")
