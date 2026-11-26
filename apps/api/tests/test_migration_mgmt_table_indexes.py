"""
Migration h2b3c4d5e6f7 (Management-table indexes for the server-driven
table standard) - additive CREATE INDEX only; upgrade / downgrade /
re-upgrade against a disposable scratch database.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "h1a2b3c4d5e6"
_THIS = "h2b3c4d5e6f7"

_EXPECTED = {
    "users": {"ix_users_display_name"},
    "user_client_assignments": {"ix_uca_status_id", "ix_uca_assignment_type"},
    "manager_employee_assignments": {"ix_mea_status"},
    "portal_announcements": {"ix_pa_display_area", "ix_pa_is_active_end_date", "ix_pa_sort_order"},
    "portal_preassignments": {"ix_portal_preassignments_status"},
}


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


def _indexes(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA index_list({table})")}
    finally:
        con.close()


def test_roundtrip(scratch_db):
    for table, names in _EXPECTED.items():
        assert names.isdisjoint(_indexes(scratch_db, table)), table

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    for table, names in _EXPECTED.items():
        assert names <= _indexes(scratch_db, table), table

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    for table, names in _EXPECTED.items():
        assert names.isdisjoint(_indexes(scratch_db, table)), table

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    for table, names in _EXPECTED.items():
        assert names <= _indexes(scratch_db, table), table
