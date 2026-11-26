"""
Migration g1a2b3c4d5e6 (audit_holds + cold-window / job-state columns) -
additive, upgrade / downgrade / re-upgrade against a disposable scratch DB.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "f9d0e1f2a3b4"
_THIS = "g1a2b3c4d5e6"


def _alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
        capture_output=True, text=True, timeout=180,
    )


@pytest.fixture()
def scratch_db(tmp_path) -> Path:
    db = tmp_path / "s.db"
    assert _alembic("upgrade", _PRIOR, db_path=db).returncode == 0
    return db


def _tables(db):
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def _cols(db, t):
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({t})")}
    finally:
        con.close()


def test_roundtrip(scratch_db):
    assert "audit_holds" not in _tables(scratch_db)
    assert "auth_cold_days" not in _cols(scratch_db, "audit_retention_config")

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "audit_holds" in _tables(scratch_db)
    assert {"scope_kind", "scope_value", "reason", "placed_by_user_id", "released_at"} <= _cols(
        scratch_db, "audit_holds"
    )
    assert {"auth_cold_days", "admin_cold_days", "operational_cold_days",
            "last_archived_at", "last_purged_at"} <= _cols(scratch_db, "audit_retention_config")

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert "audit_holds" not in _tables(scratch_db)
    assert "auth_cold_days" not in _cols(scratch_db, "audit_retention_config")

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0


def test_single_head(scratch_db):
    r = _alembic("heads", db_path=scratch_db)
    assert r.returncode == 0 and r.stdout.count("(head)") == 1
