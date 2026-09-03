"""
Migration f2a3b4c5d6e7 (users.is_protected + protected-owner data step) -
upgrade / downgrade / re-upgrade against a disposable scratch database,
and the idempotent data step that marks the existing system-owner row.

Run via subprocess (`python -m alembic ...`) so Settings.database_url
caching stays isolated per-subprocess - matches test_migration_*.py.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "e2f3a4b5c6d7"
_THIS = "f2a3b4c5d6e7"
_OWNER_EMAIL_NORMALIZED = "madushanka.weeriyasinghe@dijitalteam.com"
_OWNER_OID = "c917def8-ce81-4a38-a541-6f3fd1f21347"


def _alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.fixture()
def scratch_db(tmp_path) -> Path:
    db = tmp_path / "scratch.db"
    r = _alembic("upgrade", _PRIOR, db_path=db)
    assert r.returncode == 0, r.stderr
    return db


def _columns(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_upgrade_adds_column_downgrade_removes_it(scratch_db):
    assert "is_protected" not in _columns(scratch_db, "users")

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "is_protected" in _columns(scratch_db, "users")

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "is_protected" not in _columns(scratch_db, "users")

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "is_protected" in _columns(scratch_db, "users")


def test_data_step_marks_the_existing_owner_row(scratch_db):
    con = sqlite3.connect(scratch_db)
    con.execute(
        "INSERT INTO users (id, entra_object_id, email, email_normalized, display_name, "
        "is_portal_admin, is_active, needs_derived_reconcile, created_at, updated_at) "
        "VALUES (X'00', :oid, :email, :email, 'Owner', 0, 0, 0, '2026-01-01', '2026-01-01')",
        {"oid": _OWNER_OID, "email": _OWNER_EMAIL_NORMALIZED},
    )
    con.execute(
        "INSERT INTO users (id, entra_object_id, email, email_normalized, display_name, "
        "is_portal_admin, is_active, needs_derived_reconcile, created_at, updated_at) "
        "VALUES (X'01', 'other-oid', 'other@x.example', 'other@x.example', 'Other', 0, 1, 0, "
        "'2026-01-01', '2026-01-01')"
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        owner = con.execute(
            "SELECT is_protected, is_portal_admin, is_active FROM users WHERE email_normalized = ?",
            (_OWNER_EMAIL_NORMALIZED,),
        ).fetchone()
        other = con.execute(
            "SELECT is_protected, is_portal_admin FROM users WHERE email_normalized = 'other@x.example'"
        ).fetchone()
    finally:
        con.close()

    assert owner == (1, 1, 1)
    assert other == (0, 0)  # untouched


def test_data_step_is_a_noop_when_no_owner_row_exists(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    con = sqlite3.connect(scratch_db)
    try:
        assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    finally:
        con.close()
