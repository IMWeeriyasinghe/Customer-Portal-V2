"""
Self-contained scratch SQLite databases for the migration/CLI tests.

These tests used to copy the developer's own ``apps/api/dev.db``, which does
not exist in a clean checkout (CI), and whose contents depended on whoever
ran them. Instead each scratch database is built from the migration chain
itself (``alembic upgrade <revision>`` on an empty file) and seeded with a
few synthetic employee rows, so row-count / UUID / round-trip assertions
still run against real data.
"""
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_EMPLOYEES = 3


def run_alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(API_ROOT),
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
        capture_output=True,
        text=True,
        timeout=120,
    )


def _value_for(column: str, decl_type: str, i: int):
    t = (decl_type or "").upper()
    if column == "id" or "UUID" in t or t == "CHAR(32)":
        return uuid.uuid4().hex
    if "DATETIME" in t or "TIMESTAMP" in t:
        return "2026-01-01 00:00:00.000000"
    if t == "DATE":
        return "2026-01-01"
    if "BOOL" in t:
        return 0
    if any(k in t for k in ("INT", "NUMERIC", "FLOAT", "REAL", "DECIMAL")):
        return 0
    return f"synthetic-{column}-{i}"


def seed_synthetic_employees(db_path: Path, count: int = SYNTHETIC_EMPLOYEES) -> None:
    con = sqlite3.connect(db_path)
    try:
        cols = con.execute("PRAGMA table_info(employees)").fetchall()
        required = [(c[1], c[2]) for c in cols if (c[3] and c[4] is None) or c[5]]
        names = [n for n, _ in required]
        for i in range(count):
            values = [_value_for(n, t, i) for n, t in required]
            con.execute(
                f"INSERT INTO employees ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})", values
            )
        con.commit()
    finally:
        con.close()


def build_scratch_db(db_path: Path, revision: str) -> Path:
    result = run_alembic("upgrade", revision, db_path=db_path)
    if result.returncode != 0:
        raise RuntimeError(f"alembic upgrade {revision} failed: {result.stderr[-2000:]}")
    seed_synthetic_employees(db_path)
    return db_path
