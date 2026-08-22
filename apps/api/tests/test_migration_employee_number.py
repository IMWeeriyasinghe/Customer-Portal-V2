"""
Migration 2c5cc1d1d955 (employees.employee_number, .manager_employee_number,
ix_employees_employee_number) - upgrade/downgrade correctness against a
disposable scratch database copy. Never touches apps/api/dev.db or
apps/api/data/dev-live.db - each test works against its own temp file,
copied fresh from dev.db's schema-only shape and deleted afterward.

Run via subprocess (`python -m alembic ...`), matching how every
migration in this repo has been manually verified so far - keeps
Settings.database_url caching isolated per-subprocess rather than
mutating process-wide state other tests share.
"""
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_DEV_DB = _API_ROOT / "dev.db"
_PRIOR_REVISION = "c9d0e1f2a3b4"
_THIS_REVISION = "2c5cc1d1d955"


def _run_alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    env = {"DATABASE_URL": f"sqlite:///{db_path.as_posix()}"}
    import os

    full_env = {**os.environ, **env}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env=full_env,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture()
def scratch_db(tmp_path):
    db_path = tmp_path / "scratch_migration_test.db"
    shutil.copy(_DEV_DB, db_path)
    # Ensure the scratch copy starts at the prior revision, regardless of
    # what head dev.db itself happens to be at, so this test is not
    # order-dependent on dev.db's own current state. dev.db is always at
    # or ahead of _PRIOR_REVISION in practice (it's a real, continuously
    # migrated dev database) - "upgrade" to an earlier target is a no-op
    # in that direction, so this must walk backward via "downgrade".
    _run_alembic("downgrade", _PRIOR_REVISION, db_path=db_path)
    yield db_path


def _table_columns(db_path: Path) -> set[str]:
    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA table_info(employees)")
        return {row[1] for row in cur.fetchall()}
    finally:
        con.close()


def _index_names(db_path: Path) -> set[str]:
    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='employees'")
        return {row[0] for row in cur.fetchall()}
    finally:
        con.close()


def _employee_count(db_path: Path) -> int:
    con = sqlite3.connect(db_path)
    try:
        return con.cursor().execute("SELECT COUNT(*) FROM employees").fetchone()[0]
    finally:
        con.close()


def _employee_ids(db_path: Path) -> list[str]:
    con = sqlite3.connect(db_path)
    try:
        return [row[0] for row in con.cursor().execute("SELECT id FROM employees ORDER BY id").fetchall()]
    finally:
        con.close()


def test_upgrade_adds_both_columns_and_the_index(scratch_db):
    before_columns = _table_columns(scratch_db)
    assert "employee_number" not in before_columns
    assert "manager_employee_number" not in before_columns

    result = _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)
    assert result.returncode == 0, result.stderr

    after_columns = _table_columns(scratch_db)
    assert "employee_number" in after_columns
    assert "manager_employee_number" in after_columns
    assert "ix_employees_employee_number" in _index_names(scratch_db)


def test_downgrade_removes_both_columns_and_the_index(scratch_db):
    _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)
    result = _run_alembic("downgrade", _PRIOR_REVISION, db_path=scratch_db)
    assert result.returncode == 0, result.stderr

    columns = _table_columns(scratch_db)
    assert "employee_number" not in columns
    assert "manager_employee_number" not in columns
    assert "ix_employees_employee_number" not in _index_names(scratch_db)


def test_upgrade_never_changes_row_count_or_existing_uuids(scratch_db):
    count_before = _employee_count(scratch_db)
    ids_before = _employee_ids(scratch_db)

    _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)

    assert _employee_count(scratch_db) == count_before
    assert _employee_ids(scratch_db) == ids_before


def test_downgrade_never_changes_row_count_or_existing_uuids(scratch_db):
    _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)
    count_before = _employee_count(scratch_db)
    ids_before = _employee_ids(scratch_db)

    _run_alembic("downgrade", _PRIOR_REVISION, db_path=scratch_db)

    assert _employee_count(scratch_db) == count_before
    assert _employee_ids(scratch_db) == ids_before


def test_leading_zeros_survive_a_round_trip_write(scratch_db):
    _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)

    con = sqlite3.connect(scratch_db)
    try:
        cur = con.cursor()
        row = cur.execute("SELECT id FROM employees LIMIT 1").fetchone()
        emp_pk = row[0]
        cur.execute(
            "UPDATE employees SET employee_number=?, manager_employee_number=? WHERE id=?",
            ("00042", "00099", emp_pk),
        )
        con.commit()
        result = cur.execute(
            "SELECT employee_number, manager_employee_number FROM employees WHERE id=?", (emp_pk,)
        ).fetchone()
    finally:
        con.close()

    assert result == ("00042", "00099")


def test_existing_dependent_relationships_remain_intact_after_upgrade(scratch_db):
    """Foreign-key-referencing tables (leave_requests, employee_client_assignments, ...) are untouched."""

    def _table_exists_and_has_no_orphan(db_path: Path, table: str) -> int:
        con = sqlite3.connect(db_path)
        try:
            cur = con.cursor()
            cur.execute(
                f"SELECT COUNT(*) FROM {table} t LEFT JOIN employees e ON e.id = t.employee_id "
                "WHERE t.employee_id IS NOT NULL AND e.id IS NULL"
            )
            return cur.fetchone()[0]
        finally:
            con.close()

    before = {
        table: _table_exists_and_has_no_orphan(scratch_db, table)
        for table in ("employee_client_assignments", "leave_balance_snapshots", "leave_requests")
    }
    _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)
    after = {
        table: _table_exists_and_has_no_orphan(scratch_db, table)
        for table in ("employee_client_assignments", "leave_balance_snapshots", "leave_requests")
    }

    assert before == after == {k: 0 for k in before}


def test_single_alembic_head(scratch_db):
    result = _run_alembic("heads", db_path=scratch_db)
    assert result.returncode == 0, result.stderr
    heads = [line for line in result.stdout.splitlines() if "(head)" in line]
    assert len(heads) == 1


def test_upgrade_is_idempotent_running_twice_does_not_error(scratch_db):
    first = _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)
    second = _run_alembic("upgrade", _THIS_REVISION, db_path=scratch_db)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
