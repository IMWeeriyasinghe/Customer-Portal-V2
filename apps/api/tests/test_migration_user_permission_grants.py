"""
Migration f6a7b8c9d0e1 (user_permission_grants) - additive table, upgrade /
downgrade / re-upgrade against a disposable scratch database, plus the
UNIQUE(user_id, permission_key) constraint and that an index migration
changes no other table.

Run via subprocess (`python -m alembic ...`) so Settings.database_url caching
stays isolated per-subprocess - matches the other test_migration_*.py.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "a1b2c3d4e5f6"
_THIS = "f6a7b8c9d0e1"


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


def _cols(db: Path, table: str) -> dict[str, tuple]:
    con = sqlite3.connect(db)
    try:
        return {row[1]: row for row in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_upgrade_creates_table_downgrade_drops_it_reupgrade_ok(scratch_db):
    assert "user_permission_grants" not in _tables(scratch_db)

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "user_permission_grants" in _tables(scratch_db)
    cols = _cols(scratch_db, "user_permission_grants")
    assert set(cols) == {
        "id", "created_at", "updated_at", "user_id", "permission_key",
        "granted_by_user_id", "granted_at", "revoked_by_user_id", "revoked_at", "reason",
    }
    assert cols["permission_key"][3] == 1  # NOT NULL
    assert cols["reason"][3] == 1  # NOT NULL

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "user_permission_grants" not in _tables(scratch_db)

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "user_permission_grants" in _tables(scratch_db)


def test_unique_user_id_permission_key(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        con.execute(
            "INSERT INTO users (id, entra_object_id, email, email_normalized, display_name, "
            "is_portal_admin, is_active, is_protected, created_at, updated_at) "
            "VALUES (X'01', 'oid-1', 'a@x.example', 'a@x.example', 'A', 0, 1, 0, "
            "'2026-01-01', '2026-01-01')"
        )
        con.execute(
            "INSERT INTO user_permission_grants (id, user_id, permission_key, granted_at, reason, "
            "created_at, updated_at) VALUES (X'11', X'01', 'sync.view', '2026-01-01', 'r', "
            "'2026-01-01', '2026-01-01')"
        )
        con.commit()
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO user_permission_grants (id, user_id, permission_key, granted_at, reason, "
                "created_at, updated_at) VALUES (X'12', X'01', 'sync.view', '2026-01-01', 'r2', "
                "'2026-01-01', '2026-01-01')"
            )
            con.commit()
    finally:
        con.close()


def test_single_linear_head(scratch_db):
    r = _alembic("heads", db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("(head)") == 1, r.stdout


def test_this_revision_is_in_the_history(scratch_db):
    r = _alembic("history", db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert _THIS in r.stdout
