"""
Migration x0e1f2a3b4c5 - merchandise_requests.quantity / custom_item_name,
comment widened to 2000. Additive; existing rows read back as quantity 1;
downgrade refuses once a row uses the new columns.
"""

import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "w9d0e1f2a3b4"
_THIS = "x0e1f2a3b4c5"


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


def _columns(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {r[1] for r in con.execute("PRAGMA table_info(merchandise_requests)")}
    finally:
        con.close()


def _insert_existing_row(db: Path) -> str:
    """A pre-2.17.2 row: inserted with only the columns that existed then."""
    con = sqlite3.connect(db)
    try:
        cols = sorted(_columns(db))
        values = {c: None for c in cols}
        rid = uuid.uuid4().hex
        values.update(
            id=rid,
            idempotency_key=uuid.uuid4().hex,
            client_id=uuid.uuid4().hex,
            requester_user_id=uuid.uuid4().hex,
            requester_name="Existing",
            requester_email="e@example.com",
            item_key="gift_hamper",
            status="RECORDED_ONLY",
            attempt_count=0,
            environment="test",
            created_at="2026-11-18 00:00:00",
            updated_at="2026-11-18 00:00:00",
        )
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute(
            f"INSERT INTO merchandise_requests ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [values[c] for c in cols],
        )
        con.commit()
        return rid
    finally:
        con.close()


def test_roundtrip_preserves_existing_rows(scratch_db):
    assert {"quantity", "custom_item_name"} & _columns(scratch_db) == set()
    rid = _insert_existing_row(scratch_db)

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert {"quantity", "custom_item_name"} <= _columns(scratch_db)
    con = sqlite3.connect(scratch_db)
    row = con.execute(
        "SELECT quantity, custom_item_name, item_key FROM merchandise_requests WHERE id = ?", (rid,)
    ).fetchone()
    con.close()
    assert row == (1, None, "gift_hamper")

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert {"quantity", "custom_item_name"} & _columns(scratch_db) == set()
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0


def test_downgrade_refuses_when_rows_use_the_new_columns(scratch_db):
    _insert_existing_row(scratch_db)
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    con = sqlite3.connect(scratch_db)
    con.execute("UPDATE merchandise_requests SET quantity = 4")
    con.commit()
    con.close()
    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode != 0
    assert "Refusing to downgrade" in r.stderr
    assert "quantity" in _columns(scratch_db)
