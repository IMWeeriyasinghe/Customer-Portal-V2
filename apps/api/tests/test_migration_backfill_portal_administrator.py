"""
Migration b1c2d3e4f5a6 (backfill portal_administrator for existing
is_portal_admin users) - upgrade/downgrade against a disposable scratch
database, seeded with real user rows first.

User/role ids are inserted as plain 32-character lowercase hex strings
(never raw bytes) - that's how SQLAlchemy's Uuid() type stores a value on
SQLite (no native uuid type there, falls back to CHAR(32)); the migration
reads user_roles.user_id / users.id back through that same SQLAlchemy type,
so a raw-bytes id would round-trip incorrectly.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "a0b1c2d3e4f5"
_THIS = "b1c2d3e4f5a6"

_ADMIN_1 = "0" * 32
_ADMIN_2 = "1" * 32
_ORDINARY = "2" * 32
_PRE_EXISTING_GRANT_ID = "f" * 32


def _alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
        capture_output=True,
        text=True,
        timeout=120,
    )


def _insert_user(con, *, id_hex: str, email: str, is_portal_admin: int) -> None:
    con.execute(
        "INSERT INTO users (id, entra_object_id, email, email_normalized, display_name, "
        "is_portal_admin, is_active, needs_derived_reconcile, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 'Name', ?, 1, 0, '2026-01-01', '2026-01-01')",
        (id_hex, f"oid-{id_hex}", email, email, is_portal_admin),
    )


@pytest.fixture()
def scratch_db(tmp_path) -> Path:
    db = tmp_path / "scratch.db"
    r = _alembic("upgrade", _PRIOR, db_path=db)
    assert r.returncode == 0, r.stderr
    return db


def _admin_role_id(con) -> str:
    return con.execute("SELECT id FROM roles WHERE key = 'portal_administrator'").fetchone()[0]


def test_upgrade_grants_the_role_to_every_existing_admin_only(scratch_db):
    con = sqlite3.connect(scratch_db)
    _insert_user(con, id_hex=_ADMIN_1, email="admin1@example.com", is_portal_admin=1)
    _insert_user(con, id_hex=_ADMIN_2, email="admin2@example.com", is_portal_admin=1)
    _insert_user(con, id_hex=_ORDINARY, email="ordinary@example.com", is_portal_admin=0)
    con.commit()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        role_id = _admin_role_id(con)
        granted_user_ids = {row[0] for row in con.execute(
            "SELECT user_id FROM user_roles WHERE role_id = ?", (role_id,)
        )}
    finally:
        con.close()

    assert granted_user_ids == {_ADMIN_1, _ADMIN_2}
    assert _ORDINARY not in granted_user_ids


def test_upgrade_is_idempotent_no_duplicate_rows(scratch_db):
    con = sqlite3.connect(scratch_db)
    _insert_user(con, id_hex=_ADMIN_1, email="admin1@example.com", is_portal_admin=1)
    con.commit()
    con.close()

    r1 = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r1.returncode == 0, r1.stderr
    r2 = _alembic("upgrade", _THIS, db_path=scratch_db)  # alembic no-ops a re-run at the same head
    assert r2.returncode == 0, r2.stderr

    con = sqlite3.connect(scratch_db)
    try:
        count = con.execute("SELECT COUNT(*) FROM user_roles").fetchone()[0]
    finally:
        con.close()
    assert count == 1


def test_upgrade_skips_a_user_who_already_holds_the_role(scratch_db):
    """Migration-safety for re-running against Dev, which may already have ad-hoc grants."""
    con = sqlite3.connect(scratch_db)
    _insert_user(con, id_hex=_ADMIN_1, email="admin1@example.com", is_portal_admin=1)
    role_id = _admin_role_id(con)
    con.execute(
        "INSERT INTO user_roles (id, created_at, updated_at, user_id, role_id, granted_at) "
        "VALUES (?, '2020-01-01', '2020-01-01', ?, ?, '2020-01-01')",
        (_PRE_EXISTING_GRANT_ID, _ADMIN_1, role_id),
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        rows = con.execute(
            "SELECT id FROM user_roles WHERE user_id = ? AND role_id = ?",
            (_ADMIN_1, role_id),
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == _PRE_EXISTING_GRANT_ID  # the pre-existing row, untouched - not a new one


def test_upgrade_never_changes_users_table(scratch_db):
    con = sqlite3.connect(scratch_db)
    _insert_user(con, id_hex=_ADMIN_1, email="admin1@example.com", is_portal_admin=1)
    con.commit()
    before = con.execute("SELECT * FROM users").fetchall()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        after = con.execute("SELECT * FROM users").fetchall()
    finally:
        con.close()
    assert before == after


def test_downgrade_removes_only_the_administrator_grants_it_created(scratch_db):
    con = sqlite3.connect(scratch_db)
    _insert_user(con, id_hex=_ADMIN_1, email="admin1@example.com", is_portal_admin=1)
    con.commit()
    con.close()

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        user_roles_count = con.execute("SELECT COUNT(*) FROM user_roles").fetchone()[0]
        roles_count = con.execute("SELECT COUNT(*) FROM roles").fetchone()[0]  # untouched - a0b1c2d3e4f5's seed
        users_count = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]  # untouched
    finally:
        con.close()
    assert user_roles_count == 0
    assert roles_count == 4
    assert users_count == 1


def test_single_alembic_head(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    result = _alembic("heads", db_path=scratch_db)
    assert result.returncode == 0, result.stderr
    heads = [line for line in result.stdout.splitlines() if "(head)" in line]
    # The real guarantee: exactly one linear head, no branching. (This
    # migration is no longer the tip once later migrations are added - the
    # tip check moved to whichever migration is currently newest.)
    assert len(heads) == 1
    history = _alembic("history", db_path=scratch_db)
    assert history.returncode == 0, history.stderr
    assert _THIS in history.stdout  # this revision is on the mainline


def test_upgrade_downgrade_upgrade_round_trip(scratch_db):
    con = sqlite3.connect(scratch_db)
    _insert_user(con, id_hex=_ADMIN_1, email="admin1@example.com", is_portal_admin=1)
    con.commit()
    con.close()

    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0
    assert _alembic("downgrade", _PRIOR, db_path=scratch_db).returncode == 0
    assert _alembic("upgrade", _THIS, db_path=scratch_db).returncode == 0

    con = sqlite3.connect(scratch_db)
    try:
        count = con.execute("SELECT COUNT(*) FROM user_roles").fetchone()[0]
    finally:
        con.close()
    assert count == 1
