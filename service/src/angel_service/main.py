"""Command line of angel-service (R-OPS-1, R-OPS-2)."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from angel_service import __version__
from angel_service.config import Config, ConfigError, load_config
from angel_service.storage.database import DatabaseError, open_database
from angel_service.storage.lock import LockHeldError, StateLock
from angel_service.storage.state_dir import StateDirError, check_state_dir

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INVALID_CONFIG = 2
EXIT_LOCKED = 3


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
        The exit code: 0 normal, 2 invalid configuration, 3 lock already
        held, 1 other error.
    """
    args = _parser().parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"angel-service: configuration invalide : {exc}", file=sys.stderr)
        return EXIT_INVALID_CONFIG
    if args.check_config:
        print(f"angel-service: configuration valide : {args.config}")
        return EXIT_OK
    return _serve(config)


def _serve(config: Config) -> int:
    """Take the lock of state_dir and open the database.

    Args:
        config: the valid configuration.

    Returns:
        3 if another process holds state_dir, otherwise 1: the service is
        not available yet.
    """
    state_dir = config.server.state_dir
    try:
        check_state_dir(state_dir)
    except StateDirError as exc:
        print(f"angel-service: {exc}", file=sys.stderr)
        return EXIT_ERROR
    try:
        lock = StateLock(state_dir)
    except LockHeldError as exc:
        print(f"angel-service: {exc}", file=sys.stderr)
        return EXIT_LOCKED
    except OSError as exc:
        print(f"angel-service: verrou impossible : {exc.strerror}", file=sys.stderr)
        return EXIT_ERROR
    try:
        open_database(state_dir).close()
    except DatabaseError as exc:
        print(f"angel-service: {exc}", file=sys.stderr)
        return EXIT_ERROR
    finally:
        lock.release()
    print("angel-service: le service n'est pas encore disponible", file=sys.stderr)
    return EXIT_ERROR
