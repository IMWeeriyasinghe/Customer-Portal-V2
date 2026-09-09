"""
Migration h3c4d5e6f7a8 - seeds portal_invitations.manage into `permissions`
and a `role_permissions` edge to portal_administrator. Data-only;
upgrade / downgrade / re-upgrade against a disposable scratch database.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "h2b3c4d5e6f7"
_THIS = "h3c4d5e6f7a8"
_KEY = "portal_invitations.manage"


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


def _perm_count(db: Path) -> int:
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT count(*) FROM permissions WHERE key = ?", (_KEY,)).fetchone()[0]
    finally:
        con.close()


def _edge_count(db: Path) -> int:
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT count(*) FROM role_permissions rp "
            "JOIN permissions p ON p.id = rp.permission_id "
            "JOIN roles r ON r.id = rp.role_id "
            "WHERE p.key = ? AND r.key = 'portal_administrator'",
            (_KEY,),
        ).fetchone()[0]
    finally:
        con.close()


def test_roundtrip(scratch_db):
    assert _perm_count(scratch_db) == 0

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert _perm_count(scratch_db) == 1
    assert _edge_count(scratch_db) == 1

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert _perm_count(scratch_db) == 0
    assert _edge_count(scratch_db) == 0

    # re-upgrade is idempotent (no duplicate row / edge)
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert _perm_count(scratch_db) == 1
    assert _edge_count(scratch_db) == 1
