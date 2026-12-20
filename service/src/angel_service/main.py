"""Command line of angel-service (R-OPS-1, R-OPS-2)."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from angel_service import __version__
from angel_service.config import ConfigError, load_config

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INVALID_CONFIG = 2


def _parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="angel-service",
        description="Signature humaine avant un merge ou un run demandé par un agent.",
    )
    parser.add_argument(
        "--config", type=Path, required=True, help="fichier de configuration TOML"
    )
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="valider la configuration, puis sortir",
    )
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command.

    Args:
        argv: arguments, without the program name; default sys.argv.

    Returns:
        The exit code: 0 normal, 2 invalid configuration, 1 other error.
    """
    args = _parser().parse_args(argv)
    try:
        load_config(args.config)
    except ConfigError as exc:
        print(f"angel-service: configuration invalide : {exc}", file=sys.stderr)
        return EXIT_INVALID_CONFIG
    if args.check_config:
        print(f"angel-service: configuration valide : {args.config}")
        return EXIT_OK
    print("angel-service: le service n'est pas encore disponible", file=sys.stderr)
    return EXIT_ERROR
