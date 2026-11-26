"""
Migration h1a2b3c4d5e6 (user_sessions.auth_event / last_auth_at / renewal_count
+ ix_user_sessions_user_id_ended_at) - additive columns + index, upgrade /
downgrade / re-upgrade against a disposable scratch database.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "g1a2b3c4d5e6"
_THIS = "h1a2b3c4d5e6"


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


def _cols(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def _indexes(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA index_list({table})")}
    finally:
        con.close()


def test_roundtrip(scratch_db):
    before = _cols(scratch_db, "user_sessions")
    assert {"auth_event", "last_auth_at", "renewal_count"}.isdisjoint(before)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    after = _cols(scratch_db, "user_sessions")
    assert {"auth_event", "last_auth_at", "renewal_count"} <= after
    assert "ix_user_sessions_user_id_ended_at" in _indexes(scratch_db, "user_sessions")

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    reverted = _cols(scratch_db, "user_sessions")
    assert {"auth_event", "last_auth_at", "renewal_count"}.isdisjoint(reverted)
    assert "ix_user_sessions_user_id_ended_at" not in _indexes(scratch_db, "user_sessions")

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0


def test_existing_rows_get_safe_defaults(scratch_db):
    con = sqlite3.connect(scratch_db)
    con.execute(
        "INSERT INTO user_sessions (id, user_id, started_at, last_seen_at, ended_reason, "
        "environment, auth_method, entra_session_id, client_fingerprint, created_at, updated_at) "
        "VALUES ('s1','u1','2026-01-01','2026-01-01','', 'dev','dev','','', '2026-01-01','2026-01-01')"
    )
    con.commit()
    con.close()

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    con = sqlite3.connect(scratch_db)
    row = con.execute(
        "SELECT auth_event, last_auth_at, renewal_count FROM user_sessions WHERE id='s1'"
    ).fetchone()
    con.close()
    assert row == ("", None, 0)


def test_single_head(scratch_db):
    # Exactly one head in the whole chain - not necessarily THIS migration's
    # own revision, which stops being the head the moment a later migration
    # is added (a normal event, not a defect).
    heads = _alembic("heads", db_path=scratch_db)
    assert heads.returncode == 0, heads.stderr
    assert heads.stdout.count("(head)") == 1
    history = _alembic("history", db_path=scratch_db)
    assert history.returncode == 0, history.stderr
    assert _THIS in history.stdout  # part of the one chain, not orphaned
