"""Command line of angel-mcp (R-MCP-25).

The server itself comes with lot 5.
"""

import argparse
import sys
from collections.abc import Sequence

from angel_mcp import __version__

EXIT_ERROR = 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command.

    Args:
        argv: arguments, without the program name; default sys.argv.

    Returns:
        The exit code: 1, as the server is not available yet.
    """
    parser = argparse.ArgumentParser(
        prog="angel-mcp", description="Serveur MCP des agents pour angel-service."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args(argv)
    print("angel-mcp: le serveur n'est pas encore disponible", file=sys.stderr)
    return EXIT_ERROR
