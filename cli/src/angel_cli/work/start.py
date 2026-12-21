"""``work new`` and ``work start``: branches and folders (§5.1)."""

from pathlib import Path

from angel_cli.errors import Refused, StepError, UsageError
from angel_cli.process import colored
from angel_cli.svn import peg
from angel_cli.work.place import Place, Repository


def _checked(place: Place, repositories: list[Repository]) -> list[Repository]:
    """Refuse a folder linked to another URL, before touching anything (R-WRK-6).

    Args:
        place: the workitem's place.
        repositories: the repositories asked.

    Returns:
        Those whose folder is still missing.

    Raises:
        Refused: a folder exists and is linked elsewhere (code 3).
    """
    missing = []
    for repository in repositories:
        folder = repository.folder
        if not folder.exists() and not folder.is_symlink():
            missing.append(repository)
            continue
        url = None if folder.is_symlink() else place.session.svn.url(folder)
        if url != repository.branch:
            message = (
                f"{folder} existe et n'est pas relié à {repository.branch} :"
                " laissé intact"
            )
            raise Refused(message)
    return missing


def _branch(place: Place, repository: Repository, task: str) -> None:
    """Create the branch from trunk, if it does not exist yet (R-WRK-4).

    Args:
        place: the workitem's place.
        repository: the repository.
        task: the task.

    Raises:
        StepError: a ``trunk/`` folder appeared inside the branch.
    """
    svn = place.session.svn
    if svn.exists(repository.branch):
        return
    message = f"angel work start : tâche #{task}"
    svn.call(
        "copy",
        "--parents",
        "-m",
        message,
        "--",
        peg(repository.trunk),
        peg(repository.branch),
        show=True,
    )
    inside = f"{repository.branch}/{Path(place.work.trunk).name}"
    if svn.exists(inside):
        message = (
            f"{inside} existe : branche créée deux fois en même temps,"
            " à vérifier à la main"
        )
        raise StepError(message)


def run_start(place: Place, task: str, names: tuple[str, ...]) -> None:
    """Create what is missing; what exists is not changed (R-WRK-3).

    Args:
        place: the workitem's place.
        task: the task.
        names: the repositories.

    Raises:
        UsageError: no repository, or a task already done (code 2).
    """
    if not names:
        message = "work start demande au moins un --repo"
        raise UsageError(message)
    status = str(place.session.ken.show(task).get("status") or "")
    if status == "done":
        message = f"tâche #{task} terminée : refusé"
        raise UsageError(message)
    repositories = [place.repository(task, name) for name in dict.fromkeys(names)]
    missing = _checked(place, repositories)
    for repository in repositories:
        _branch(place, repository, task)
    for repository in missing:
        repository.folder.parent.mkdir(parents=True, exist_ok=True)
        place.session.svn.call(
            "checkout",
            "--ignore-externals",
            "--",
            peg(repository.branch),
            str(repository.folder),
            show=True,
        )
    if status == "todo":
        place.session.ken.update(task, status="doing")
    for repository in repositories:
        place.session.runner.echo(
            colored(f"{repository.name} : {repository.folder}", "ok")
        )


def run_new(
    place: Place, title: str, desc_file: Path | None, names: tuple[str, ...]
) -> str:
    """Create the task in ``todo``; with ``--repo``, start it.

    Args:
        place: the workitem's place.
        title: the title.
        desc_file: the description, if any.
        names: the repositories, possibly none.

    Returns:
        The task.
    """
    task = place.session.ken.add(title, desc_file)
    place.session.runner.echo(colored(f"tâche #{task} créée", "ok"))
    if names:
        run_start(place, task, names)
    return task
