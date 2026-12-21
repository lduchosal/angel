"""``work sync``: merge trunk into the working folder, without commit (§5.3)."""

from angel_cli.errors import Refused, StepError
from angel_cli.process import colored, error
from angel_cli.svn import peg
from angel_cli.work.place import Place, Repository


def _folders(place: Place, task: str, names: tuple[str, ...]) -> list[Repository]:
    """The working folders, all checked before any change (R-WRK-11).

    Args:
        place: the workitem's place.
        task: the task.
        names: the repositories, all those present by default.

    Returns:
        The repositories, each with a clean folder.

    Raises:
        Refused: a folder is missing, linked elsewhere, or holds changes (code 3).
    """
    repositories = place.chosen(task, names)
    for repository in repositories:
        folder = repository.folder
        if folder.is_symlink() or place.session.svn.url(folder) != repository.branch:
            message = f"{repository.name} : {folder} n'est pas la copie de {repository.branch}"
            raise Refused(message)
        local = [
            c.path for c in place.session.svn.status(folder) if c.item != "unversioned"
        ]
        if local:
            message = (
                f"{repository.name} : modifications non committées"
                f" ({', '.join(local)}) : committer ou annuler d'abord"
            )
            raise Refused(message)
    return repositories


def run_sync(place: Place, task: str, names: tuple[str, ...]) -> None:
    """``svn update``, then merge trunk with ``--accept postpone`` (R-WRK-12).

    Args:
        place: the workitem's place.
        task: the task.
        names: the repositories.

    Raises:
        StepError: conflicts left to resolve by hand (code 1).
    """
    svn = place.session.svn
    conflicted = []
    for repository in _folders(place, task, names):
        folder = repository.folder
        svn.call("update", "--ignore-externals", ".", cwd=folder, show=True)
        svn.call(
            "merge",
            "--accept",
            "postpone",
            "--",
            peg(repository.trunk),
            ".",
            cwd=folder,
            show=True,
            check=False,
        )
        conflicts = [c.path for c in svn.status(folder, relative=True) if c.conflicted]
        if conflicts:
            error(f"{repository.name} : conflit sur {', '.join(conflicts)}")
            conflicted.append(repository.name)
        else:
            place.session.runner.echo(
                colored(
                    f"{repository.name} : trunk fusionné, à relire puis committer", "ok"
                )
            )
    if conflicted:
        message = (
            f"conflits dans {', '.join(conflicted)} : les résoudre, puis"
            " svn resolve et svn commit dans le dossier de travail"
        )
        raise StepError(message)
