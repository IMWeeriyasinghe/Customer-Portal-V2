"""
Migrations f7b8c9d0e1f2 (user_sessions) and f8c9d0e1f2a3
(audit_events.app_session_id) - additive, upgrade / downgrade / re-upgrade
against a disposable scratch database, and that the audit column arrives
NOT NULL DEFAULT '' with existing rows untouched.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_BEFORE_SESSIONS = "f6a7b8c9d0e1"
_SESSIONS = "f7b8c9d0e1f2"
_AUDIT_COL = "f8c9d0e1f2a3"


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
    r = _alembic("upgrade", _BEFORE_SESSIONS, db_path=db)
    assert r.returncode == 0, r.stderr
    return db


def _tables(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def _cols(db: Path, table: str) -> dict[str, tuple]:
    con = sqlite3.connect(db)
    try:
        return {row[1]: row for row in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_user_sessions_table_roundtrips(scratch_db):
    assert "user_sessions" not in _tables(scratch_db)
    r = _alembic("upgrade", _SESSIONS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    cols = _cols(scratch_db, "user_sessions")
    assert {"user_id", "started_at", "last_seen_at", "ended_at", "ended_reason",
            "environment", "auth_method", "entra_session_id", "client_fingerprint"} <= set(cols)

    r = _alembic("downgrade", _BEFORE_SESSIONS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "user_sessions" not in _tables(scratch_db)

    r = _alembic("upgrade", _SESSIONS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr


def test_audit_app_session_id_column_roundtrips(scratch_db):
    r = _alembic("upgrade", _SESSIONS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "app_session_id" not in _cols(scratch_db, "audit_events")

    # a pre-existing audit row
    con = sqlite3.connect(scratch_db)
    con.execute(
        "INSERT INTO users (id, entra_object_id, email, email_normalized, display_name, "
        "is_portal_admin, is_active, is_protected, created_at, updated_at) "
        "VALUES (X'0A', 'oid', 'a@x.example', 'a@x.example', 'A', 0, 1, 0, '2026-01-01', '2026-01-01')"
    )
    con.execute(
        "INSERT INTO audit_events (id, actor_user_id, action, correlation_id, target_type, target_id, "
        "details, created_at, updated_at) VALUES (X'0B', X'0A', 'role.granted', 'c', 'user', 'u', "
        "'{}', '2026-01-01', '2026-01-01')"
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _AUDIT_COL, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    col = _cols(scratch_db, "audit_events")["app_session_id"]
    assert col[3] == 1  # NOT NULL
    assert (col[4] or "").strip("'") == ""  # DEFAULT ''

    con = sqlite3.connect(scratch_db)
    try:
        row = con.execute(
            "SELECT app_session_id, action FROM audit_events WHERE correlation_id = 'c'"
        ).fetchone()
    finally:
        con.close()
    assert row == ("", "role.granted")

    r = _alembic("downgrade", _SESSIONS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "app_session_id" not in _cols(scratch_db, "audit_events")


def test_single_linear_head(scratch_db):
    r = _alembic("heads", db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("(head)") == 1, r.stdout
