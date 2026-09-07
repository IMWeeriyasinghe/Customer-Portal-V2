"""
Migration c5e7f9a1b3d5 (employees.preferred_name) - additive column,
upgrade / downgrade / re-upgrade against a disposable scratch database,
plus the NOT NULL DEFAULT '' contract and that existing rows are
untouched.

Run via subprocess (`python -m alembic ...`) so Settings.database_url
caching stays isolated per-subprocess - matches the other test_migration_*.py.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "b1c2d3e4f5a6"
_THIS = "c5e7f9a1b3d5"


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


def _table_info(db: Path, table: str) -> dict[str, tuple]:
    con = sqlite3.connect(db)
    try:
        # (cid, name, type, notnull, dflt_value, pk)
        return {row[1]: row for row in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_upgrade_adds_column_downgrade_removes_it_reupgrade_ok(scratch_db):
    assert "preferred_name" not in _table_info(scratch_db, "employees")

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    cols = _table_info(scratch_db, "employees")
    assert "preferred_name" in cols
    _cid, _name, col_type, notnull, dflt, _pk = cols["preferred_name"]
    assert col_type.upper().startswith("VARCHAR")
    assert notnull == 1  # NOT NULL
    assert (dflt or "").strip("'") == ""  # DEFAULT ''

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "preferred_name" not in _table_info(scratch_db, "employees")

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "preferred_name" in _table_info(scratch_db, "employees")


def test_existing_rows_get_empty_string_and_are_otherwise_untouched(scratch_db):
    con = sqlite3.connect(scratch_db)
    con.execute(
        "INSERT INTO employees (id, bamboo_employee_id, employee_number, first_name, last_name, "
        "display_name, work_email, mobile_phone, job_title, status, photo_url, work_pattern, "
        "public_holiday_calendar, manager_name, manager_email, manager_bamboo_id, "
        "manager_employee_number, employment_lifecycle_state, created_at, updated_at) "
        "VALUES (X'00', '1001', '5001', 'Madushanka', 'Weeriyasinghe', 'Madushanka Weeriyasinghe', "
        "'m@x.example', '', 'Engineer', 'Active', '', '', '', '', '', '', '', 'ACTIVE', "
        "'2026-01-01', '2026-01-01')"
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        row = con.execute(
            "SELECT preferred_name, first_name, last_name, display_name FROM employees "
            "WHERE bamboo_employee_id = '1001'"
        ).fetchone()
    finally:
        con.close()
    assert row == ("", "Madushanka", "Weeriyasinghe", "Madushanka Weeriyasinghe")
