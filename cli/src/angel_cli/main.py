"""Command group ``angel``.

The commands come with lots CLI-1 and CLI-2.
"""

import click

from angel_cli import __version__


@click.group()
@click.version_option(__version__, prog_name="angel")
def cli() -> None:
    """Commande locale des agents et des opérateurs, dans un méta-dépôt svn."""
