"""``work diff``: what the merge would bring to trunk (§5.2, R-WRK-8 to 10)."""

import dataclasses
import re
import sys
import tempfile
from pathlib import Path

from angel_cli.errors import StepError
from angel_cli.process import colored, error
from angel_cli.svn import Change, peg
from angel_cli.work.place import Place, Repository

MERGEINFO = "svn:mergeinfo"
PROPERTY = re.compile(r"^(?:Added|Modified|Deleted): (\S+)$", re.MULTILINE)


@dataclasses.dataclass(frozen=True)
class Preview:
    """The result of merging the branch in a fresh copy of trunk."""

    repository: Repository
    branch_revision: int
    changes: list[Change]
    diff: str

    @property
    def conflicts(self) -> list[str]:
        """The paths in conflict."""
        return sorted(change.path for change in self.changes if change.conflicted)

    @property
    def merged(self) -> bool:
        """True when only ``svn:mergeinfo`` would change (R-WRK-14)."""
        if any(change.item not in {"normal", "none"} for change in self.changes):
            return False
        return all(name == MERGEINFO for name in PROPERTY.findall(self.diff))


def preview(place: Place, repository: Repository) -> Preview:
    """Merge the branch in a temporary copy of trunk, removed afterwards (§7.2).

    Args:
        place: the workitem's place.
        repository: the repository.

    Returns:
        What the merge would change.

    Raises:
        StepError: svn merge failed without a conflict.
    """
    svn = place.session.svn
    branch = svn.revision(repository.branch)
    trunk = svn.revision(repository.trunk)
    with tempfile.TemporaryDirectory(prefix="angel-diff-") as temporary:
        folder = Path(temporary) / "trunk"
        svn.call(
            "checkout",
            "--ignore-externals",
            "-r",
            str(trunk),
            "--",
            peg(repository.trunk),
            str(folder),
        )
        merged = svn.call(
            "merge",
            "--accept",
            "postpone",
            "--",
            f"{repository.branch}@{branch}",
            ".",
            cwd=folder,
            check=False,
        )
        changes = svn.status(folder, relative=True)
        result = Preview(repository, branch, changes, "")
        if merged.returncode != 0 and not result.conflicts:
            message = (
                f"{repository.name} : svn merge a échoué ({merged.stderr.strip()})"
            )
            raise StepError(message)
        diff = svn.call(
            "diff", "--internal-diff", "--show-copies-as-adds", ".", cwd=folder
        ).stdout
    return Preview(repository, branch, changes, diff)


def warn_local(place: Place, repository: Repository) -> None:
    """Say on standard error that local changes are not in the result (R-WRK-10).

    Args:
        place: the workitem's place.
        repository: the repository.
    """
    if not repository.folder.is_dir() or repository.folder.is_symlink():
        return
    local = [
        c.path
        for c in place.session.svn.status(repository.folder)
        if c.item != "unversioned"
    ]
    if local:
        error(
            f"{repository.name} : {len(local)} modification(s) locale(s) non committée(s),"
            " absente(s) de ce résultat"
        )


def run_diff(place: Place, task: str, names: tuple[str, ...]) -> None:
    """Show, per repository, the diff and the revision for ``svn_merge``.

    Args:
        place: the workitem's place.
        task: the task.
        names: the repositories, all those present by default.

    Raises:
        StepError: a conflict (code 1), with the paths and what to do.
    """
    conflicted = []
    for repository in place.chosen(task, names):
        warn_local(place, repository)
        result = preview(place, repository)
        if result.conflicts:
            error(f"{repository.name} : conflit sur {', '.join(result.conflicts)}")
            conflicted.append(repository.name)
            continue
        sys.stdout.write(result.diff)
        place.session.runner.echo(
            colored(
                f"{repository.name} : révision à donner à svn_merge :"
                f" {result.branch_revision}",
                "ok",
            )
        )
    if conflicted:
        message = (
            f"conflit dans {', '.join(conflicted)} : lancer angel work sync {task}"
        )
        raise StepError(message)
