"""
Migration s5f6a7b8c9d0 - ADD COLUMN entra_directory.display_name.
Additive; upgrade / downgrade / re-upgrade against a disposable scratch DB.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "r4e5f6a7b8c9"
_THIS = "s5f6a7b8c9d0"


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


def _cols(db: Path, table: str) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    finally:
        con.close()


def test_roundtrip(scratch_db):
    assert "display_name" not in _cols(scratch_db, "entra_directory")

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "display_name" in _cols(scratch_db, "entra_directory")

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert "display_name" not in _cols(scratch_db, "entra_directory")

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "display_name" in _cols(scratch_db, "entra_directory")
