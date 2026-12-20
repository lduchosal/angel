"""Tests of the ``angel`` command group skeleton."""

from click.testing import CliRunner

from angel_cli import __version__
from angel_cli.main import cli


def test_cli_version() -> None:
    result = CliRunner().invoke(cli, ["--version"])
    assert result.exit_code == 0
    assert result.output == f"angel, version {__version__}\n"


def test_cli_help_in_french() -> None:
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "méta-dépôt svn" in result.output
