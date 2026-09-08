"""
Migration a1b2c3d4e5f6 - additive, index-only performance indexes on
audit_events / sync_runs. upgrade / downgrade / re-upgrade against a
disposable scratch database, and that the four indexes are created and
dropped as declared.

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
_PRIOR = "c5e7f9a1b3d5"
_THIS = "a1b2c3d4e5f6"

_EXPECTED_INDEXES = {
    "ix_audit_events_created_at_id",
    "ix_audit_events_actor_user_id_created_at",
    "ix_audit_events_action_created_at",
    "ix_sync_runs_started_at_id",
}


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


def _index_names(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'ix_%'"
        ).fetchall()
        return {r[0] for r in rows}
    finally:
        con.close()


def test_upgrade_creates_indexes_downgrade_drops_them_reupgrade_ok(scratch_db):
    before = _index_names(scratch_db)
    assert _EXPECTED_INDEXES.isdisjoint(before)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    after_up = _index_names(scratch_db)
    assert _EXPECTED_INDEXES <= after_up

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    after_down = _index_names(scratch_db)
    assert _EXPECTED_INDEXES.isdisjoint(after_down)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert _EXPECTED_INDEXES <= _index_names(scratch_db)


def test_single_linear_head(scratch_db):
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    heads = _alembic("heads", db_path=scratch_db)
    assert heads.returncode == 0, heads.stderr
    assert len([ln for ln in heads.stdout.splitlines() if "(head)" in ln]) == 1
    history = _alembic("history", db_path=scratch_db)
    assert _THIS in history.stdout


def test_indexes_do_not_change_row_data(scratch_db):
    """An index-only migration must not touch a single row."""
    con = sqlite3.connect(scratch_db)
    con.execute(
        "INSERT INTO audit_events (id, actor_user_id, action, correlation_id, "
        "target_type, target_id, details, created_at, updated_at) "
        "VALUES ('a', 'u', 'x.y', 'c', '', '', '{}', '2026-01-01', '2026-01-01')"
    )
    con.commit()
    con.close()

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0

    con = sqlite3.connect(scratch_db)
    try:
        row = con.execute("SELECT action, correlation_id FROM audit_events WHERE id = 'a'").fetchone()
    finally:
        con.close()
    assert row == ("x.y", "c")
