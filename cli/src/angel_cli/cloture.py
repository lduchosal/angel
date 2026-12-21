"""``angel cloture``: commit, summarize and close a task (specification-cli.md §8)."""

import dataclasses
import functools
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

from angel_cli.errors import StepError, UsageError
from angel_cli.process import colored, error
from angel_cli.publish import run_publish
from angel_cli.session import Session
from angel_cli.update import run_update

TLDR = "**TL;DR** — "
DETAIL = "<!-- angel cloture : détail -->"
AGAIN = {"publication": "angel publish", "mise à jour": "angel update"}
PENDING = {"modified", "added", "deleted", "replaced", "conflicted", "missing"}


@dataclasses.dataclass(frozen=True)
class Closing:
    """The options of ``angel cloture``."""

    task: str
    tldr: str
    section: str
    detail_file: Path | None
    commit: tuple[str, ...]
    message: str | None
    allow_pending: bool
    publish: bool

    @classmethod
    def from_options(cls, task: str, options: Mapping[str, object]) -> "Closing":
        """Read the options given by click.

        Args:
            task: the checked task identifier.
            options: the other options, by name.

        Returns:
            The options of the command.
        """
        detail = options.get("detail_file")
        commit = options.get("commit")
        message = options.get("message")
        return cls(
            task,
            str(options["tldr"]),
            str(options["section"]),
            detail if isinstance(detail, Path) else None,
            tuple(str(path) for path in commit) if isinstance(commit, tuple) else (),
            message if isinstance(message, str) else None,
            bool(options.get("allow_pending")),
            not options.get("no_publish"),
        )


def description(current: str, tldr: str, detail: str | None) -> str:
    """The new description: TL;DR, original, then the detail (R-CLO-3).

    Running again replaces the TL;DR and the detail, never the original.

    Args:
        current: the description in kenboard.
        tldr: the summary.
        detail: the content of ``--detail-file``, if any.

    Returns:
        The description to write.
    """
    original = current.split(f"\n\n{DETAIL}\n", 1)[0]
    if original.startswith(TLDR):
        original = original.split("\n\n", 1)[1] if "\n\n" in original else ""
    parts = [f"{TLDR}{tldr}", original] if original else [f"{TLDR}{tldr}"]
    text = "\n\n".join(parts)
    if detail is not None:
        text += f"\n\n{DETAIL}\n---\n\n{detail}"
    return text


def _pending(session: Session) -> list[str]:
    """Versioned changes left in the meta-repository and its externals.

    Args:
        session: the command's context.

    Returns:
        Their paths.
    """
    root = session.config.root
    changes = session.svn.xml("status", "--", str(root)).iter("entry")
    return [
        entry.get("path", "")
        for entry in changes
        if (status := entry.find("wc-status")) is not None
        and (status.get("item") in PENDING or status.get("props") in PENDING)
    ]


def _summarize(session: Session, closing: Closing, task: dict[str, object]) -> None:
    """Write the TL;DR, the original description and the detail (R-CLO-3).

    Args:
        session: the command's context.
        closing: the options.
        task: the task, as ken shows it.
    """
    detail = None
    if closing.detail_file is not None:
        detail = closing.detail_file.read_text(encoding="utf-8")
    text = description(str(task.get("description") or ""), closing.tldr, detail)
    with tempfile.TemporaryDirectory(prefix="angel-cloture-") as folder:
        path = Path(folder) / "description.md"
        path.write_text(text, encoding="utf-8")
        session.ken.update(closing.task, desc_file=path)


def _first_steps(
    session: Session, closing: Closing
) -> list[tuple[str, Callable[[], None]]]:
    """Steps 1 to 4: a failure stops everything, the task stays open (R-CLO-1).

    Args:
        session: the command's context.
        closing: the options.

    Returns:
        The named steps.
    """
    task = functools.cache(lambda: session.ken.show(closing.task))

    def commit() -> None:
        """Commit the paths of ``--commit``, if any."""
        if closing.commit:
            title = str(task().get("title") or "")
            message = closing.message or f"{title} (ken #{closing.task})"
            session.svn.commit(list(closing.commit), message, session.config.root)

    def check() -> None:
        """Refuse versioned changes left, unless ``--allow-pending``.

        Raises:
            StepError: changes left.
        """
        left = [] if closing.allow_pending else _pending(session)
        if left:
            message = f"modifications en attente : {', '.join(left)}"
            raise StepError(message)

    return [
        ("1. commit", commit),
        ("2. contrôle", check),
        ("3. tldr", lambda: _summarize(session, closing, task())),
        (
            "4. classement",
            lambda: session.ken.wiki("groom", closing.task, closing.section),
        ),
    ]


def _last_steps(session: Session, closing: Closing) -> None:
    """Steps 6 and 7; a failure leaves the task done (R-CLO-2).

    Args:
        session: the command's context.
        closing: the options.

    Raises:
        StepError: step 6 or 7 failed, with the command to run again.
    """
    failed = []
    steps = [("7. mise à jour", run_update)]
    if closing.publish:
        steps.insert(0, ("6. publication", run_publish))
    for name, step in steps:
        try:
            step(session)
        except StepError as exc:
            error(f"{name} : {exc.message}")
            failed.append(name.split(" ", 1)[1])
    if failed:
        again = " puis ".join(AGAIN[name] for name in failed)
        message = (
            f"tâche #{closing.task} fermée ; {', '.join(failed)} en échec :"
            f" relancer {again}"
        )
        raise StepError(message)


def run_cloture(session: Session, closing: Closing) -> None:
    """Close a task, only at a human's request (R-CLO-4).

    Args:
        session: the command's context.
        closing: the options.

    Raises:
        StepError: a step failed.
        UsageError: the detail file is unreadable.
    """
    if closing.detail_file is not None and not closing.detail_file.is_file():
        message = f"--detail-file {closing.detail_file} : fichier introuvable"
        raise UsageError(message)
    if session.dry_run:
        for planned in (
            "1. commit",
            "2. contrôle",
            "3. tldr",
            "4. classement",
            "5. fin",
        ):
            session.runner.echo(f"à faire : {planned}")
        session.runner.echo(
            f"à faire : {'6. publication, ' if closing.publish else ''}7. mise à jour"
        )
        return
    for name, step in _first_steps(session, closing):
        try:
            step()
        except StepError as exc:
            message = f"{name} : {exc.message} ; tâche #{closing.task} laissée ouverte"
            raise StepError(message) from None
    session.ken.done(closing.task)
    session.runner.echo(colored(f"tâche #{closing.task} fermée", "ok"))
    _last_steps(session, closing)
