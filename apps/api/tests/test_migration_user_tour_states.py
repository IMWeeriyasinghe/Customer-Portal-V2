"""
Migration t6a7b8c9d0e1 - CREATE TABLE user_tour_states. Additive;
upgrade / downgrade / re-upgrade against a disposable scratch DB.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "s5f6a7b8c9d0"
_THIS = "t6a7b8c9d0e1"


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
    assert "user_tour_states" not in _tables(scratch_db)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "user_tour_states" in _tables(scratch_db)

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert "user_tour_states" not in _tables(scratch_db)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "user_tour_states" in _tables(scratch_db)
