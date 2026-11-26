"""
Migration z2a3b4c5d6e7 - Branded Merchandise catalogue (v2.20.0). Additive:
four new tables, three nullable request columns, two permissions. Historic
requests (including retired "t_shirt" rows) are untouched; re-running is a
no-op; downgrade refuses once catalogue data exists.
"""

import json
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "y1f2a3b4c5d6"
_THIS = "z2a3b4c5d6e7"
_NEW_TABLES = {
    "merchandise_products",
    "merchandise_variants",
    "merchandise_product_images",
    "merchandise_request_artworks",
}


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


def _q(db: Path, sql: str, params: tuple = ()) -> list[tuple]:
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _tables(db: Path) -> set[str]:
    return {r[0] for r in _q(db, "SELECT name FROM sqlite_master WHERE type='table'")}


def _request_columns(db: Path) -> set[str]:
    return {r[1] for r in _q(db, "PRAGMA table_info(merchandise_requests)")}


def _insert_historic_tshirt(db: Path) -> str:
    cols = sorted(_request_columns(db))
    values = {c: None for c in cols}
    rid = uuid.uuid4().hex
    values.update(
        id=rid,
        idempotency_key=uuid.uuid4().hex,
        client_id=uuid.uuid4().hex,
        requester_user_id=uuid.uuid4().hex,
        requester_name="Historic",
        requester_email="h@example.com",
        item_key="t_shirt",
        quantity=4,
        details=json.dumps({"size": "M", "colour": "Navy"}),
        comment="Front logo",
        status="SUBMITTED",
        hubspot_ticket_id="12345",
        attempt_count=1,
        environment="test",
        created_at="2026-11-18 00:00:00",
        updated_at="2026-11-18 00:00:00",
    )
    con = sqlite3.connect(db)
    try:
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute(
            f"INSERT INTO merchandise_requests ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [values[c] for c in cols],
        )
        con.commit()
    finally:
        con.close()
    return rid


def test_upgrade_is_additive_and_preserves_historic_requests(scratch_db):
    rid = _insert_historic_tshirt(scratch_db)
    before = _q(scratch_db, "SELECT * FROM merchandise_requests WHERE id = ?", (rid,))
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert _NEW_TABLES <= _tables(scratch_db)
    assert {"product_id", "variant_id", "product_snapshot"} <= _request_columns(scratch_db)
    row = _q(
        scratch_db,
        "SELECT item_key, quantity, details, comment, status, hubspot_ticket_id, product_id, variant_id, "
        "product_snapshot FROM merchandise_requests WHERE id = ?",
        (rid,),
    )[0]
    assert row[:6] == (
        "t_shirt",
        4,
        json.dumps({"size": "M", "colour": "Navy"}),
        "Front logo",
        "SUBMITTED",
        "12345",
    )
    assert row[6:] == (None, None, None)  # never re-mapped to a product
    # Every pre-existing column value is byte-identical.
    after = _q(scratch_db, "SELECT * FROM merchandise_requests WHERE id = ?", (rid,))
    assert after[0][: len(before[0])] == before[0]
    keys = {r[0] for r in _q(scratch_db, "SELECT [key] FROM permissions")}
    assert {"merchandise_catalogue.view", "merchandise_catalogue.manage"} <= keys


def test_rerun_is_a_noop_and_single_head(scratch_db):
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert _alembic("stamp", _PRIOR, db_path=scratch_db).returncode == 0
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    perms = _q(scratch_db, "SELECT COUNT(*) FROM permissions WHERE [key] LIKE 'merchandise_catalogue.%'")
    assert perms[0][0] == 2
    heads = _alembic("heads", db_path=scratch_db)
    # Single head, whichever revision it is (later migrations build on this one).
    assert heads.stdout.count("(head)") == 1, heads.stdout


def test_downgrade_roundtrip_when_empty(scratch_db):
    rid = _insert_historic_tshirt(scratch_db)
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert not (_NEW_TABLES & _tables(scratch_db))
    assert not ({"product_id", "variant_id", "product_snapshot"} & _request_columns(scratch_db))
    assert _q(scratch_db, "SELECT item_key FROM merchandise_requests WHERE id = ?", (rid,)) == [("t_shirt",)]
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0


def test_downgrade_refuses_once_a_product_exists(scratch_db):
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    user_id = uuid.uuid4().hex
    con = sqlite3.connect(scratch_db)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute(
        "INSERT INTO merchandise_products (id, created_at, updated_at, name, product_type, status, is_available, "
        "display_order, sizes, colours, measurement_fields, measurements, created_by_user_id) "
        "VALUES (?, '2026-11-19', '2026-11-19', 'Polo', 'T-Shirt', 'DRAFT', 1, 0, '[]', '[]', '[]', '{}', ?)",
        (uuid.uuid4().hex, user_id),
    )
    con.commit()
    con.close()
    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode != 0 and "Refusing to downgrade" in r.stderr
    assert _NEW_TABLES <= _tables(scratch_db)
