"""
Migration r4e5f6a7b8c9 - CREATE TABLE entra_directory_sync_state, seeded
with one singleton row. Additive; upgrade / downgrade / re-upgrade against
a disposable scratch DB.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "q3a4b5c6d7e8"
_THIS = "r4e5f6a7b8c9"


def _alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
        capture_output=True,
        text=True,
        timeout=180,
    )


@pytest.fixture()
def scratch_db(tmp_path) -> Path:
    db = tmp_path / "scratch.db"
    r = _alembic("upgrade", _PRIOR, db_path=db)
    assert r.returncode == 0, r.stderr
    return db


def _tables(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def _cols(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def _rows(db: Path, table: str) -> list[tuple]:
    con = sqlite3.connect(db)
    try:
        return con.execute(f"SELECT * FROM {table}").fetchall()
    finally:
        con.close()


def test_roundtrip(scratch_db):
    assert "entra_directory_sync_state" not in _tables(scratch_db)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "entra_directory_sync_state" in _tables(scratch_db)
    assert {
        "id", "last_attempted_at", "last_success_at", "last_error",
        "users_retrieved", "created_count", "updated_count", "removed_count",
    } <= _cols(scratch_db, "entra_directory_sync_state")

    # The one singleton row must exist from the moment this migration runs -
    # app code never has to lazily create it (same convention as sync_locks).
    rows = _rows(scratch_db, "entra_directory_sync_state")
    assert len(rows) == 1

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert "entra_directory_sync_state" not in _tables(scratch_db)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "entra_directory_sync_state" in _tables(scratch_db)
    assert len(_rows(scratch_db, "entra_directory_sync_state")) == 1
