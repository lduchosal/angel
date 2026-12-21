"""Calls to ken, the command of kenboard (specification-cli.md §5, §7, §8)."""

import json
import re
from pathlib import Path

from angel_cli.errors import StepError, UsageError
from angel_cli.process import Runner

TASK = re.compile(r"[0-9]{1,10}", re.ASCII)


def task_id(value: str) -> str:
    """Check the identifier of a kenboard task.

    Args:
        value: given by the user.

    Returns:
        The same.

    Raises:
        UsageError: not 1 to 10 digits.
    """
    if TASK.fullmatch(value) is None:
        message = f"identifiant de tâche invalide : {value!r} (1 à 10 chiffres)"
        raise UsageError(message)
    return value


class Ken:
    """Ken, found in the venv of the CLI or in PATH (R-CLI-11)."""

    def __init__(self, runner: Runner) -> None:
        """Keep the runner.

        Args:
            runner: starts commands.
        """
        self.runner = runner

    def _json(self, *args: str, show: bool = False) -> dict[str, object]:
        """Run ken with ``--json`` and read its answer.

        Args:
            args: the subcommand and its arguments.
            show: print it first, as it changes something.

        Returns:
            The JSON object.

        Raises:
            StepError: not a JSON object.
        """
        output = self.runner.run(["ken", *args, "--json"], show=show).stdout
        try:
            value = json.loads(output)
        except json.JSONDecodeError:
            value = None
        if not isinstance(value, dict):
            message = f"réponse de ken {args[0]} illisible"
            raise StepError(message)
        return value

    def show(self, task: str) -> dict[str, object]:
        """Read a task.

        Args:
            task: its identifier.

        Returns:
            Its fields: ``title``, ``status``, ``description``.
        """
        return self._json("show", task_id(task))

    def add(self, title: str, desc_file: Path | None) -> str:
        """Create a task in ``todo``.

        Args:
            title: its title.
            desc_file: its description, if any.

        Returns:
            Its identifier.

        Raises:
            StepError: no identifier in the answer.
        """
        args = ["add", title, "--status", "todo"]
        if desc_file is not None:
            args += ["--desc-file", str(desc_file)]
        created = self._json(*args, show=True).get("id")
        if not isinstance(created, int) or isinstance(created, bool):
            message = "ken add n'a pas rendu d'identifiant"
            raise StepError(message)
        return str(created)

    def update(
        self, task: str, *, status: str | None = None, desc_file: Path | None = None
    ) -> None:
        """Change the status or the description of a task.

        Args:
            task: its identifier.
            status: the new status, if any.
            desc_file: the new description, if any.
        """
        args = ["ken", "update", task_id(task)]
        if status is not None:
            args += ["--status", status]
        if desc_file is not None:
            args += ["--desc-file", str(desc_file)]
        self.runner.run(args, show=True)

    def done(self, task: str) -> None:
        """Mark a task as done.

        Args:
            task: its identifier.
        """
        self.runner.run(["ken", "done", task_id(task)], show=True)

    def wiki(self, *args: str) -> None:
        """Run ``ken wiki ARGS``.

        Args:
            args: groom, sync or build, and their arguments.
        """
        self.runner.run(["ken", "wiki", *args], show=True)
