"""
Migration f9d0e1f2a3b4 (audit_retention_config) - additive singleton table,
upgrade / downgrade / re-upgrade against a disposable scratch database, and
the final single linear head across the whole Phase 2-8 chain.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "f8c9d0e1f2a3"
_THIS = "f9d0e1f2a3b4"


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


def test_roundtrip(scratch_db):
    assert "audit_retention_config" not in _tables(scratch_db)
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "audit_retention_config" in _tables(scratch_db)

    con = sqlite3.connect(scratch_db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(audit_retention_config)")}
    con.close()
    assert {"auth_hot_days", "admin_hot_days", "operational_hot_days",
            "cold_enabled", "archive_destination", "updated_by_user_id"} <= cols

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert "audit_retention_config" not in _tables(scratch_db)
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0


def test_full_chain_is_a_single_linear_head(scratch_db):
    """
    The whole migration chain must resolve to exactly one head, and a plain
    ``upgrade head`` must land on it. Revision-agnostic on purpose: later
    additive migrations (the 2.3.0 Management release adds several) extend the
    chain, and this test must keep passing as the head advances - it guards
    linearity, not a specific final revision.
    """
    heads = _alembic("heads", db_path=scratch_db)
    assert heads.returncode == 0, heads.stderr
    assert heads.stdout.count("(head)") == 1, heads.stdout
    head_rev = heads.stdout.split()[0].strip()

    up = _alembic("upgrade", "head", db_path=scratch_db)
    assert up.returncode == 0, up.stderr

    current = _alembic("current", db_path=scratch_db)
    assert current.returncode == 0, current.stderr
    assert head_rev in current.stdout, (head_rev, current.stdout)
