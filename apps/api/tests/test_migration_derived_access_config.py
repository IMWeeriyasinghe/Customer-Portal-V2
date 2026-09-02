"""
Migration c4d6e8a0b2f3 (derived_access_config table + data-seed step) -
upgrade / downgrade / re-upgrade against a disposable scratch database,
and the data step that seeds the singleton row from THIS environment's
current DERIVED_ACCESS_* flags so the migration is behaviourally inert.

Run via subprocess (`python -m alembic ...`) so Settings.database_url and
the flag env vars stay isolated per-subprocess - matches the other
test_migration_*.py files.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "f2a3b4c5d6e7"
_THIS = "c4d6e8a0b2f3"


def _alembic(*args: str, db_path: Path, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"}
    # Make sure a flag inherited from the caller's shell can't perturb the
    # "all flags off" default cases.
    for k in (
        "DERIVED_ACCESS_READ_ENABLED",
        "DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED",
        "DERIVED_ACCESS_SYNC_RECONCILE_ENABLED",
    ):
        env.pop(k, None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env=env,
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


def _tables(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def _row(db: Path):
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT id, phase, auto_maintenance_enabled, last_reconcile_at, last_reconcile_result "
            "FROM derived_access_config"
        ).fetchall()
    finally:
        con.close()


def test_upgrade_creates_table_downgrade_drops_it(scratch_db):
    assert "derived_access_config" not in _tables(scratch_db)

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "derived_access_config" in _tables(scratch_db)

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "derived_access_config" not in _tables(scratch_db)

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "derived_access_config" in _tables(scratch_db)
    # re-upgrade re-seeds the singleton from a clean slate
    assert _row(scratch_db) == [("singleton", "NEW", 0, None, "{}")]


def test_data_step_seeds_dormant_when_flags_off(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    rows = _row(scratch_db)
    assert rows == [("singleton", "NEW", 0, None, "{}")]


def test_data_step_seeds_active_when_flags_on(scratch_db):
    r = _alembic(
        "upgrade",
        _THIS,
        db_path=scratch_db,
        extra_env={
            "DERIVED_ACCESS_READ_ENABLED": "true",
            "DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED": "true",
            "DERIVED_ACCESS_SYNC_RECONCILE_ENABLED": "true",
        },
    )
    assert r.returncode == 0, r.stderr
    rows = _row(scratch_db)
    assert len(rows) == 1
    _id, phase, auto, last_reconcile_at, last_result = rows[0]
    assert (phase, auto) == ("ACTIVE", 1)
    assert last_reconcile_at is not None
    assert last_result == "{}"  # a freshly-migrated env has no reconcile record yet


def test_data_step_seeds_active_read_only_when_only_read_is_on(scratch_db):
    # read on, both reconcile flags off (they agree) -> ACTIVE but auto off.
    r = _alembic(
        "upgrade", _THIS, db_path=scratch_db, extra_env={"DERIVED_ACCESS_READ_ENABLED": "true"}
    )
    assert r.returncode == 0, r.stderr
    _id, phase, auto, _lra, _res = _row(scratch_db)[0]
    assert (phase, auto) == ("ACTIVE", 0)


def test_data_step_refuses_a_mixed_reconcile_flag_set(scratch_db):
    # sync != login: the single "automatic maintenance" bit cannot
    # represent it, so the migration refuses rather than silently widen
    # one of the two automatic paths.
    r = _alembic(
        "upgrade",
        _THIS,
        db_path=scratch_db,
        extra_env={
            "DERIVED_ACCESS_READ_ENABLED": "true",
            "DERIVED_ACCESS_SYNC_RECONCILE_ENABLED": "true",
            "DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED": "false",
        },
    )
    assert r.returncode != 0
    assert "DERIVED_ACCESS_SYNC_RECONCILE_ENABLED" in r.stderr
    assert "derived_access_config" not in _tables(scratch_db)
