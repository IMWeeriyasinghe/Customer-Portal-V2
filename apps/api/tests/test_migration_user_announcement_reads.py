"""
Migration a3b4c5d6e7f8 - CREATE TABLE user_announcement_reads. Additive and
guarded; upgrade / downgrade / re-upgrade / re-run against a disposable
scratch DB.
"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "z2a3b4c5d6e7"
_THIS = "a3b4c5d6e7f8"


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


def _unique_on_user_and_announcement(db: Path) -> bool:
    con = sqlite3.connect(db)
    try:
        for (name,) in con.execute(
            "SELECT name FROM pragma_index_list('user_announcement_reads') WHERE [unique]=1"
        ):
            cols = [r[0] for r in con.execute(f"SELECT name FROM pragma_index_info('{name}')")]
            if cols == ["user_id", "announcement_id"]:
                return True
        return False
    finally:
        con.close()


def test_roundtrip(scratch_db):
    assert "user_announcement_reads" not in _tables(scratch_db)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "user_announcement_reads" in _tables(scratch_db)
    assert _unique_on_user_and_announcement(scratch_db)

    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert "user_announcement_reads" not in _tables(scratch_db)

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert "user_announcement_reads" in _tables(scratch_db)


def test_rerun_is_a_noop_and_single_head(scratch_db):
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert _alembic("stamp", _PRIOR, db_path=scratch_db).returncode == 0
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    heads = _alembic("heads", db_path=scratch_db)
    assert heads.stdout.count("(head)") == 1, heads.stdout


def test_existing_rows_untouched(scratch_db):
    con = sqlite3.connect(scratch_db)
    try:
        before = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        con.close()
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    con = sqlite3.connect(scratch_db)
    try:
        assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == before
        assert con.execute("SELECT COUNT(*) FROM user_announcement_reads").fetchone()[0] == 0
    finally:
        con.close()
