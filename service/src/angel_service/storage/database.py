"""Opening the SQLite database of state_dir (R-DB-1 to R-DB-3)."""

import contextlib
import os
import sqlite3
import stat
from collections.abc import Iterator
from pathlib import Path

from angel_service.storage.schema import SCHEMA, SCHEMA_VERSION

DATABASE_NAME = "angel.db"
_PRAGMAS = {"journal_mode": "wal", "synchronous": 2, "foreign_keys": 1}


class DatabaseError(Exception):
    """The database cannot be used: rights, version, or SQLite error."""


def open_database(state_dir: Path) -> sqlite3.Connection:
    """Open the database of ``state_dir``, creating it at the current schema.

    Args:
        state_dir: the configured state directory.

    Returns:
        A connection in autocommit mode: transactions are explicit.

    Raises:
        DatabaseError: database open to others, newer than this program, or
            unusable.
    """
    path = state_dir / DATABASE_NAME
    _create_private(path)
    # The routes are async: one event loop thread uses the connection, but
    # not always the thread that opened it. A worker thread opens its own.
    connection = sqlite3.connect(path, autocommit=True, check_same_thread=False)
    try:
        _configure(connection)
        _migrate(connection)
    except sqlite3.Error as exc:
        connection.close()
        message = f"base inutilisable : {exc}"
        raise DatabaseError(message) from None
    except DatabaseError:
        connection.close()
        raise
    return connection


@contextlib.contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block in one write transaction, taken at once (BEGIN IMMEDIATE).

    Args:
        connection: an autocommit connection.

    Yields:
        The connection; the block is committed, or rolled back on error or
        early exit.
    """
    connection.execute("BEGIN IMMEDIATE")
    committed = False
    try:
        yield connection
        connection.execute("COMMIT")
        committed = True
    finally:
        if not committed:
            connection.execute("ROLLBACK")


def _create_private(path: Path) -> None:
    """Create the file with mode 0600, or check an existing one.

    Args:
        path: the database file.

    Raises:
        DatabaseError: not a regular file, a symbolic link, or open to the
            group or others.
    """
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        descriptor = os.open(path, flags, 0o600)
    except OSError as exc:
        message = f"base inaccessible : {exc.strerror}"
        raise DatabaseError(message) from None
    try:
        info = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if not stat.S_ISREG(info.st_mode):
        message = "la base n'est pas un fichier ordinaire"
        raise DatabaseError(message)
    if info.st_mode & 0o077:
        mode = stat.S_IMODE(info.st_mode)
        message = f"base accessible au groupe ou aux autres (mode {mode:04o})"
        raise DatabaseError(message)


def _configure(connection: sqlite3.Connection) -> None:
    """Set and check the pragmas of R-DB-1.

    Args:
        connection: the new connection.

    Raises:
        DatabaseError: SQLite did not take a pragma.
    """
    connection.execute("PRAGMA busy_timeout = 5000")
    for name, wanted in _PRAGMAS.items():
        connection.execute(f"PRAGMA {name} = {wanted}")
        (value,) = connection.execute(f"PRAGMA {name}").fetchone()
        if value != wanted:
            message = f"PRAGMA {name} vaut {value}, attendu {wanted}"
            raise DatabaseError(message)


def _migrate(connection: sqlite3.Connection) -> None:
    """Create the schema of an empty base; refuse a newer one (R-DB-2).

    Args:
        connection: the configured connection.

    Raises:
        DatabaseError: the base comes from a newer program.
    """
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    if version > SCHEMA_VERSION:
        message = f"base au schéma {version}, ce programme connaît le {SCHEMA_VERSION}"
        raise DatabaseError(message)
    if version == SCHEMA_VERSION:
        return
    with transaction(connection):
        for statement in _statements(SCHEMA):
            connection.execute(statement)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _statements(script: str) -> list[str]:
    """Split a script into complete statements; triggers stay whole.

    Args:
        script: SQL statements separated by semicolons.

    Returns:
        The statements, in order.
    """
    statements: list[str] = []
    current = ""
    for line in script.splitlines(keepends=True):
        current += line
        if sqlite3.complete_statement(current):
            statements.append(current.strip())
            current = ""
    return statements
