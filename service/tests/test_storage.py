"""SQLite database, constraints of the schema and lock of state_dir (§12, R-ARC-4)."""

import dataclasses
import os
import sqlite3
import stat
from pathlib import Path

import pytest

from angel_service.state import Status
from angel_service.storage import database as database_module
from angel_service.storage.database import (
    DatabaseError,
    open_database,
    transaction,
)
from angel_service.storage.lock import LockHeldError, StateLock
from angel_service.storage.schema import SCHEMA_VERSION

TABLES = {
    "requests",
    "approvals",
    "challenges",
    "sessions",
    "credential_counters",
    "events",
}


def test_r_db_1_file_and_pragmas(database: sqlite3.Connection, state_dir: Path) -> None:
    mode = stat.S_IMODE((state_dir / "angel.db").stat().st_mode)
    assert mode == 0o600
    assert database.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert database.execute("PRAGMA synchronous").fetchone() == (2,)
    assert database.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_r_db_2_tables_and_version(database: sqlite3.Connection) -> None:
    names = {
        name
        for (name,) in database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert names == TABLES
    assert database.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)


def test_r_db_2_reopen_keeps_data(state_dir: Path, store, reach) -> None:
    request = reach(Status.PENDING, 1)
    again = open_database(state_dir)
    try:
        row = again.execute("SELECT status FROM requests WHERE id = ?", (request.id,))
        assert row.fetchone() == ("pending",)
    finally:
        again.close()


def test_r_db_2_newer_base_refused(state_dir: Path) -> None:
    open_database(state_dir).close()
    connection = sqlite3.connect(state_dir / "angel.db")
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.close()
    with pytest.raises(DatabaseError, match="schéma 2, ce programme connaît le 1"):
        open_database(state_dir)


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o660])
def test_r_db_1_base_open_to_others(state_dir: Path, mode: int) -> None:
    path = state_dir / "angel.db"
    path.touch(mode=0o600)
    path.chmod(mode)
    with pytest.raises(DatabaseError, match=f"mode {mode:04o}"):
        open_database(state_dir)


def test_r_db_1_symbolic_link_refused(state_dir: Path, tmp_path: Path) -> None:
    target = tmp_path / "ailleurs.db"
    target.touch(mode=0o600)
    (state_dir / "angel.db").symlink_to(target)
    with pytest.raises(DatabaseError, match="base inaccessible"):
        open_database(state_dir)


def test_r_db_1_not_a_regular_file(state_dir: Path) -> None:
    os.mkfifo(state_dir / "angel.db", 0o600)
    with pytest.raises(DatabaseError, match="pas un fichier ordinaire"):
        open_database(state_dir)


def test_r_db_1_not_a_database(state_dir: Path) -> None:
    path = state_dir / "angel.db"
    path.write_bytes(b"ceci n'est pas une base SQLite" * 100)
    path.chmod(0o600)
    with pytest.raises(DatabaseError, match="base inutilisable"):
        open_database(state_dir)


def test_r_db_1_pragma_not_taken(state_dir: Path, monkeypatch) -> None:
    monkeypatch.setitem(database_module._PRAGMAS, "synchronous", 7)
    with pytest.raises(DatabaseError, match=r"PRAGMA synchronous vaut \d, attendu 7"):
        open_database(state_dir)


def test_transaction_rolls_back(database: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError), transaction(database):
        database.execute("INSERT INTO credential_counters VALUES ('a', 1)")
        raise RuntimeError
    assert database.execute("SELECT count(*) FROM credential_counters").fetchone() == (
        0,
    )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE requests SET payload = x'00' WHERE id = ?",
        "UPDATE requests SET payload_sha256 = x'00' WHERE id = ?",
        "UPDATE requests SET pending_at = '2099-01-01T00:00:00Z' WHERE id = ?",
        "UPDATE requests SET expires_at = '2099-01-01T00:00:00Z' WHERE id = ?",
    ],
)
def test_r_req_2_payload_frozen(database: sqlite3.Connection, reach, statement) -> None:
    request = reach(Status.APPROVED, 1)
    with pytest.raises(sqlite3.IntegrityError, match="payload figé"):
        database.execute(statement, (request.id,))


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE requests SET id = 'autre' WHERE id = ?",
        "UPDATE requests SET agent = 'agent-b' WHERE id = ?",
        "UPDATE requests SET kind = 'merge' WHERE id = ?",
        "UPDATE requests SET task = '2' WHERE id = ?",
        "UPDATE requests SET reason = 'autre' WHERE id = ?",
        "UPDATE requests SET submission = x'00' WHERE id = ?",
        "UPDATE requests SET submission_sha256 = x'00' WHERE id = ?",
        "UPDATE requests SET created_at = '2026-01-01T00:00:00Z' WHERE id = ?",
    ],
)
def test_r_req_2_identity_frozen(
    database: sqlite3.Connection, reach, statement
) -> None:
    request = reach(Status.PREPARING, 1)
    with pytest.raises(sqlite3.IntegrityError, match="champ non modifiable"):
        database.execute(statement, (request.id,))


@pytest.mark.parametrize(
    ("status", "statement"),
    [
        (Status.PENDING, "UPDATE requests SET decided_by = 'x' WHERE id = ?"),
        (Status.REJECTED, "UPDATE requests SET decided_by = 'x' WHERE id = ?"),
        (Status.REJECTED, "UPDATE requests SET decision_comment = 'x' WHERE id = ?"),
        (Status.APPROVED, "UPDATE requests SET decided_by = 'x' WHERE id = ?"),
    ],
)
def test_decision_written_only_when_leaving_pending(
    database: sqlite3.Connection, reach, status, statement
) -> None:
    request = reach(status, 1)
    with pytest.raises(sqlite3.IntegrityError, match="décision écrite"):
        database.execute(statement, (request.id,))


@pytest.mark.parametrize(
    ("by", "comment"), [(None, "non"), ("alice", ""), ("alice", "x" * 501)]
)
def test_decision_checked(database: sqlite3.Connection, reach, by, comment) -> None:
    request = reach(Status.PENDING, 1)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        database.execute(
            "UPDATE requests SET status = 'rejected', decided_by = ?,"
            " decision_comment = ? WHERE id = ?",
            (by, comment, request.id),
        )


def test_r_sta_1_pending_needs_a_payload(database: sqlite3.Connection, reach) -> None:
    request = reach(Status.PREPARING, 1)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        database.execute(
            "UPDATE requests SET status = 'pending' WHERE id = ?", (request.id,)
        )


@pytest.mark.parametrize(
    "statement",
    ["DELETE FROM requests", "DELETE FROM approvals", "DELETE FROM events"],
)
def test_r_db_3_never_deleted(database: sqlite3.Connection, reach, statement) -> None:
    reach(Status.APPROVED, 1)
    with pytest.raises(sqlite3.IntegrityError, match="conserv"):
        database.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE approvals SET request_id = request_id",
        "UPDATE events SET request_id = request_id",
    ],
)
def test_r_db_3_never_changed(database: sqlite3.Connection, reach, statement) -> None:
    reach(Status.APPROVED, 1)
    with pytest.raises(sqlite3.IntegrityError, match="non modifiable"):
        database.execute(statement)


def test_p2_one_approval_per_request(reach, approve_request, store) -> None:
    request = reach(Status.PENDING, 1)
    approve_request(request)
    with pytest.raises(sqlite3.IntegrityError):
        approve_request(request)
    assert store.get(request.id).status is Status.APPROVED


@pytest.mark.parametrize("status", [Status.PREPARING, Status.EXPIRED, Status.REJECTED])
def test_p1_approval_only_while_pending(reach, approve_request, status) -> None:
    request = reach(status, 1)
    with pytest.raises(sqlite3.IntegrityError, match="non signable"):
        approve_request(request)


def test_p3_approval_of_the_same_payload(reach, approve_request) -> None:
    request = reach(Status.PENDING, 1)
    other = reach(Status.PENDING, 2)
    forged = dataclasses.replace(request, payload_sha256=other.payload_sha256)
    with pytest.raises(sqlite3.IntegrityError, match="non signable"):
        approve_request(forged)


def test_r_arc_4_second_lock_refused(state_dir: Path) -> None:
    lock = StateLock(state_dir)
    with pytest.raises(LockHeldError, match="déjà utilisé"):
        StateLock(state_dir)
    lock.release()
    StateLock(state_dir).release()
    assert stat.S_IMODE((state_dir / "angel.lock").stat().st_mode) == 0o600


def test_transaction_rolls_back_on_early_close(database: sqlite3.Connection) -> None:
    block = transaction(database)
    connection = block.__enter__()
    connection.execute("INSERT INTO credential_counters VALUES ('a', 1)")
    block.gen.close()
    assert database.execute("SELECT count(*) FROM credential_counters").fetchone() == (
        0,
    )
