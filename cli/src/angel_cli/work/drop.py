"""``work drop``: remove the folders and the branches (§5.4)."""

import os
import shlex
import shutil
from pathlib import Path

from angel_cli.errors import Refused
from angel_cli.process import colored, error
from angel_cli.svn import peg
from angel_cli.work.diff import preview
from angel_cli.work.place import Place, Repository


def _safe_folder(place: Place, repository: Repository) -> Path | None:
    """The folder to remove, checked: real path under ``work.directory``, right branch.

    Never follows a symbolic link (R-WRK-16).

    Args:
        place: the workitem's place.
        repository: the repository.

    Returns:
        The folder, or None when there is none.

    Raises:
        Refused: a link, outside ``work.directory``, or linked elsewhere.
    """
    folder = repository.folder
    real = Path(os.path.realpath(folder))
    inside = Path(os.path.realpath(place.work.directory))
    linked = folder.is_symlink() or folder.parent.is_symlink()
    if linked or inside not in real.parents:
        message = f"{folder} : lien symbolique ou hors de {inside}, refusé"
        raise Refused(message)
    if not folder.exists():
        return None
    if place.session.svn.url(real) != repository.branch:
        message = f"{folder} n'est pas relié à {repository.branch}"
        raise Refused(message)
    return real


def _losses(place: Place, repository: Repository, folder: Path | None) -> list[str]:
    """What would be lost: local changes, unversioned files, unmerged changes.

    Args:
        place: the workitem's place.
        repository: the repository.
        folder: its checked folder, if any.

    Returns:
        One line per kind of loss.
    """
    losses = []
    if folder is not None:
        changes = place.session.svn.status(folder, relative=True)
        local = [c.path for c in changes if c.item != "unversioned"]
        unversioned = [c.path for c in changes if c.item == "unversioned"]
        if local:
            losses.append(f"modification locale : {', '.join(local)}")
        if unversioned:
            losses.append(f"fichier non versionné : {', '.join(unversioned)}")
    if place.session.svn.exists(repository.branch):
        result = preview(place, repository)
        if not result.merged:
            losses.append(f"changement non fusionné jusqu'à r{result.branch_revision}")
    return losses


def run_drop(place: Place, task: str, *, force: bool) -> None:
    """Check every repository, then remove; ``drop`` keeps the task's state (R-WRK-17).

    Args:
        place: the workitem's place.
        task: the task.
        force: remove even with losses (R-WRK-15).

    Raises:
        Refused: losses without ``--force``, nothing removed (R-WRK-13).
    """
    checked = []
    for repository in place.present(task):
        folder = _safe_folder(place, repository)
        losses = _losses(place, repository, folder)
        if losses and not force:
            message = f"{repository.name} : {' ; '.join(losses)} ; rien n'est supprimé"
            raise Refused(message)
        checked.append((repository, folder, losses))
    svn = place.session.svn
    for repository, folder, losses in checked:
        for loss in losses:
            error(f"{repository.name} : perdu : {loss}")
        if any(loss.startswith(("modification", "fichier")) for loss in losses):
            error(
                f"{repository.name} : ce qui n'a jamais été committé est irrécupérable"
            )
        if svn.exists(repository.branch):
            revision = svn.revision(repository.branch)
            message = f"angel work drop : tâche #{task}"
            svn.call("delete", "-m", message, "--", peg(repository.branch), show=True)
            restore = shlex.join(
                [
                    "svn",
                    "copy",
                    "-m",
                    f"restauration de la tâche #{task}",
                    f"{repository.branch}@{revision}",
                    repository.branch,
                ]
            )
            place.session.runner.echo(f"{repository.name} : pour restaurer : {restore}")
        if folder is not None:
            place.session.runner.echo(f"$ rm -r {folder}")
            shutil.rmtree(folder)
    top = place.folder(task)
    if top.is_dir() and not top.is_symlink() and not any(top.iterdir()):
        top.rmdir()
    place.session.runner.echo(colored(f"tâche #{task} : workitem supprimé", "ok"))
