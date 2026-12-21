"""The ``angel work`` group (§5): never writes to trunk (R-CLI-3)."""

from pathlib import Path

import click

from angel_cli.ken import task_id
from angel_cli.session import Session
from angel_cli.work.diff import run_diff
from angel_cli.work.drop import run_drop
from angel_cli.work.listing import run_list
from angel_cli.work.place import Place
from angel_cli.work.start import run_new, run_start
from angel_cli.work.sync import run_sync

REPO = click.option(
    "--repo", "repos", multiple=True, help="Dépôt : un external ou root_name."
)


def _place() -> Place:
    """The place of the workitems, for the session of the current folder.

    Returns:
        The place.
    """
    return Place.of(Session.here())


@click.group()
def work() -> None:
    """Workitems : une branche et un dossier par tâche et par dépôt."""


@work.command()
@click.argument("title")
@click.option(
    "--desc-file",
    type=click.Path(path_type=Path, dir_okay=False, exists=True),
    help="Description de la tâche.",
)
@REPO
def new(title: str, desc_file: Path | None, repos: tuple[str, ...]) -> None:
    """Crée la tâche en todo ; avec --repo, la démarre."""
    run_new(_place(), title, desc_file, repos)


@work.command()
@click.argument("task")
@REPO
def start(task: str, repos: tuple[str, ...]) -> None:
    """Crée branches et dossiers ; la tâche passe de todo à doing."""
    run_start(_place(), task_id(task), repos)


@work.command(name="list")
@click.option("--json", "as_json", is_flag=True, help="Sortie JSON.")
def list_(*, as_json: bool) -> None:
    """Workitems de l'agent : tâche, dépôts, modifications, demandes."""
    run_list(_place(), as_json=as_json)


@work.command()
@click.argument("task")
@REPO
def diff(task: str, repos: tuple[str, ...]) -> None:
    """Ce que le merge apporterait à trunk."""
    run_diff(_place(), task_id(task), repos)


@work.command()
@click.argument("task")
@REPO
def sync(task: str, repos: tuple[str, ...]) -> None:
    """Fusionne trunk dans le dossier de travail, sans committer."""
    run_sync(_place(), task_id(task), repos)


@work.command()
@click.argument("task")
@click.option("--force", is_flag=True, help="Supprimer malgré les pertes.")
def drop(task: str, *, force: bool) -> None:
    """Supprime dossiers et branches ; l'état de la tâche ne change pas."""
    run_drop(_place(), task_id(task), force=force)
