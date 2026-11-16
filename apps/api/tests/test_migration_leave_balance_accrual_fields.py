"""
Migration u7b8c9d0e1f2 (leave_balance_snapshots accrual fields) - additive
nullable columns, upgrade / downgrade / re-upgrade against a disposable
scratch database; existing snapshot rows are untouched and read back NULL.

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
_PRIOR = "t6a7b8c9d0e1"
_THIS = "u7b8c9d0e1f2"
_NEW_COLUMNS = ("time_accrued", "available_balance", "time_scheduled", "adjustments", "balance_effective_date")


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


def _columns(db: Path) -> dict[str, tuple]:
    con = sqlite3.connect(db)
    try:
        # (cid, name, type, notnull, dflt_value, pk)
        return {row[1]: row for row in con.execute("PRAGMA table_info(leave_balance_snapshots)")}
    finally:
        con.close()


def test_upgrade_adds_nullable_columns_downgrade_removes_them_reupgrade_ok(scratch_db):
    assert not set(_NEW_COLUMNS) & set(_columns(scratch_db))

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    cols = _columns(scratch_db)
    for name in _NEW_COLUMNS:
        assert name in cols, name
        assert cols[name][3] == 0, f"{name} must be nullable"
        assert cols[name][4] is None, f"{name} must have no default"

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert not set(_NEW_COLUMNS) & set(_columns(scratch_db))

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert set(_NEW_COLUMNS) <= set(_columns(scratch_db))


def test_existing_snapshot_rows_are_untouched_and_read_null(scratch_db):
    con = sqlite3.connect(scratch_db)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute(
        "INSERT INTO leave_balance_snapshots (id, employee_id, leave_type_id, as_of_date, balance, "
        "used_year_to_date, units, retrieved_at, created_at, updated_at) VALUES "
        "(X'03', X'01', X'02', '2026-08-18', 40.0, 8.0, 'hours', '2026-08-18', '2026-08-18', '2026-08-18')"
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        columns = ", ".join(("balance", "used_year_to_date", "units", *_NEW_COLUMNS))
        row = con.execute(f"SELECT {columns} FROM leave_balance_snapshots").fetchone()
    finally:
        con.close()
    assert row[:3] == (40.0, 8.0, "hours")
    assert row[3:] == (None,) * len(_NEW_COLUMNS)
