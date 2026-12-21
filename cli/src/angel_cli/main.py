"""Command group ``angel`` and its common options (specification-cli.md §4)."""

from pathlib import Path

import click

from angel_cli import __version__
from angel_cli.cloture import Closing, run_cloture
from angel_cli.errors import CliError, UsageError
from angel_cli.ken import task_id
from angel_cli.ping.command import Options, run_ping
from angel_cli.process import colored, error
from angel_cli.publish import run_publish
from angel_cli.session import Session
from angel_cli.update import run_update
from angel_cli.work.command import work


class AngelGroup(click.Group):
    """Turns the errors of the CLI into their message and exit code (R-CLI-14)."""

    def invoke(self, ctx: click.Context) -> object:
        """Run the command, showing a CliError on standard error.

        Args:
            ctx: the click context.

        Returns:
            What the command returns.
        """
        try:
            return super().invoke(ctx)
        except CliError as exc:
            error(exc.message)
            ctx.exit(exc.code)


def refuse_on_agent(current: Session, command: str) -> None:
    """Refuse a command that commits to trunk, on an agent's account (R-CLI-20).

    Args:
        current: the session.
        command: the command's name.

    Raises:
        UsageError: an agent's account, without ``--dry-run`` (code 2).
    """
    if current.agent and not current.dry_run:
        message = (
            f"angel {command} committe dans trunk : refusé sur un compte d'agent,"
            " sauf avec --dry-run"
        )
        raise UsageError(message)


@click.group(cls=AngelGroup)
@click.version_option(__version__, prog_name="angel")
def cli() -> None:
    """Commande locale des agents et des opérateurs, dans un méta-dépôt svn."""


@cli.command()
@click.option(
    "--no-commit",
    is_flag=True,
    help="Ne rien modifier dans vsix_dir ; imposé sur un compte d'agent.",
)
def update(*, no_commit: bool) -> None:
    """Met à jour les externals, les outils et les extensions."""
    current = Session.here(no_commit=no_commit)
    if current.agent and not no_commit:
        current.runner.echo(colored("compte d'agent : --no-commit appliqué", "warn"))
        current.no_commit = True
    run_update(current)


@cli.command()
@click.option("--dry-run", is_flag=True, help="Afficher les étapes sans rien écrire.")
def publish(*, dry_run: bool) -> None:
    """Génère, committe et déploie le wiki."""
    current = Session.here(dry_run=dry_run)
    refuse_on_agent(current, "publish")
    run_publish(current)


@cli.command()
@click.argument("task")
@click.option("--tldr", required=True, help="Résumé placé en tête de la description.")
@click.option("--section", required=True, help="Section du wiki (ken wiki groom).")
@click.option(
    "--detail-file",
    type=click.Path(path_type=Path, dir_okay=False),
    help="Détail ajouté après la description.",
)
@click.option("--commit", "commit", multiple=True, help="Chemin à committer.")
@click.option("-m", "message", help="Message du commit ; par défaut le titre.")
@click.option("--allow-pending", is_flag=True, help="Accepter des modifications.")
@click.option("--no-publish", is_flag=True, help="Ne pas publier le wiki.")
@click.option("--dry-run", is_flag=True, help="Afficher les étapes sans rien écrire.")
def cloture(task: str, **options: object) -> None:
    """Clôture une tâche : commit, TL;DR, classement, fin, publication, mise à jour.

    À lancer seulement à la demande d'un humain (R-CLO-4).
    """
    current = Session.here(dry_run=bool(options["dry_run"]))
    refuse_on_agent(current, "cloture")
    run_cloture(current, Closing.from_options(task_id(task), options))


@cli.command()
@click.option("--interval", type=click.FloatRange(min=0), default=2.0, help="Secondes.")
@click.option(
    "--timeout", type=click.IntRange(1, 60000), default=1000, help="Millisecondes."
)
@click.option("--only", default="", help="Hôtes à suivre : H1,H2.")
@click.option("--sort", type=click.Choice(["wave", "alpha"]), default="wave")
@click.option("--ticks", type=click.IntRange(min=0), default=0, help="0 : sans fin.")
def ping(interval: float, timeout: int, only: str, sort: str, ticks: int) -> None:
    """Suit le redémarrage des hôtes de l'inventaire ansible."""
    hosts = tuple(name for name in only.split(",") if name)
    run_ping(Session.here(), Options(interval, timeout, hosts, sort, ticks))


cli.add_command(work)
