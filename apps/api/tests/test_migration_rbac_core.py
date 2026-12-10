"""
Migration a0b1c2d3e4f5 (roles, permissions, role_permissions, user_roles) -
upgrade / downgrade / re-upgrade against a disposable scratch database, the
idempotent catalogue seed, and single-head verification.

Run via subprocess (`python -m alembic ...`) so Settings.database_url caching
stays isolated per-subprocess - matches the other test_migration_*.py files.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR = "c4d6e8a0b2f3"
_THIS = "a0b1c2d3e4f5"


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


def _tables(db: Path) -> set[str]:
    con = sqlite3.connect(db)
    try:
        return {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def _count(db: Path, table: str) -> int:
    con = sqlite3.connect(db)
    try:
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        con.close()


def test_upgrade_adds_all_four_tables_downgrade_removes_them(scratch_db):
    before = _tables(scratch_db)
    for table in ("roles", "permissions", "role_permissions", "user_roles"):
        assert table not in before

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    after = _tables(scratch_db)
    for table in ("roles", "permissions", "role_permissions", "user_roles"):
        assert table in after

    r = _alembic("downgrade", _PRIOR, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    after_down = _tables(scratch_db)
    for table in ("roles", "permissions", "role_permissions", "user_roles"):
        assert table not in after_down

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    assert "roles" in _tables(scratch_db)


def test_seed_counts_after_upgrade(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    assert _count(scratch_db, "permissions") == 16
    assert _count(scratch_db, "roles") == 4
    assert _count(scratch_db, "user_roles") == 0  # backfilled by a later migration, not this one


def test_administrator_role_seeded_with_edges_to_every_permission(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        admin_id = con.execute(
            "SELECT id FROM roles WHERE key = 'portal_administrator'"
        ).fetchone()
        assert admin_id is not None
        edge_count = con.execute(
            "SELECT COUNT(*) FROM role_permissions WHERE role_id = ?", admin_id
        ).fetchone()[0]
        permission_count = con.execute("SELECT COUNT(*) FROM permissions").fetchone()[0]
        assert edge_count == permission_count == 16
    finally:
        con.close()


def test_org_wide_viewer_seeded_with_zero_edges(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        viewer_id = con.execute(
            "SELECT id FROM roles WHERE key = 'org_wide_viewer'"
        ).fetchone()
        assert viewer_id is not None
        edge_count = con.execute(
            "SELECT COUNT(*) FROM role_permissions WHERE role_id = ?", viewer_id
        ).fetchone()[0]
        assert edge_count == 0
    finally:
        con.close()


def test_all_four_role_keys_present(scratch_db):
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        keys = {row[0] for row in con.execute("SELECT key FROM roles")}
    finally:
        con.close()

    assert keys == {
        "org_wide_viewer",
        "portal_content_editor",
        "portal_operations_manager",
        "portal_administrator",
    }
    assert "portal_user" not in keys  # implicit baseline persona - never seeded


def test_user_roles_has_a_database_level_unique_constraint_on_user_id_role_id(scratch_db):
    """
    Enforcement must come from the database itself, not only application code
    - insert two rows with the same (user_id, role_id) via raw SQL directly
    against the migrated schema (bypassing the ORM/repository entirely) and
    confirm the second is rejected.
    """
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        role_id = con.execute("SELECT id FROM roles LIMIT 1").fetchone()[0]
        user_id = b"\x00" * 16
        con.execute(
            "INSERT INTO user_roles (id, created_at, updated_at, user_id, role_id, granted_at) "
            "VALUES (?, '2026-01-01', '2026-01-01', ?, ?, '2026-01-01')",
            (b"\x01" * 16, user_id, role_id),
        )
        con.commit()

        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO user_roles (id, created_at, updated_at, user_id, role_id, granted_at) "
                "VALUES (?, '2026-01-01', '2026-01-01', ?, ?, '2026-01-01')",
                (b"\x02" * 16, user_id, role_id),
            )
            con.commit()

        count = con.execute(
            "SELECT COUNT(*) FROM user_roles WHERE user_id = ? AND role_id = ?", (user_id, role_id)
        ).fetchone()[0]
        assert count == 1
    finally:
        con.close()


def test_user_roles_duplicate_still_rejected_when_the_existing_row_is_revoked(scratch_db):
    """The constraint is on (user_id, role_id) alone, not filtered by revoked_at."""
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        role_id = con.execute("SELECT id FROM roles LIMIT 1").fetchone()[0]
        user_id = b"\x10" * 16
        con.execute(
            "INSERT INTO user_roles (id, created_at, updated_at, user_id, role_id, granted_at, revoked_at) "
            "VALUES (?, '2026-01-01', '2026-01-01', ?, ?, '2026-01-01', '2026-01-02')",
            (b"\x11" * 16, user_id, role_id),
        )
        con.commit()

        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO user_roles (id, created_at, updated_at, user_id, role_id, granted_at) "
                "VALUES (?, '2026-01-01', '2026-01-01', ?, ?, '2026-01-03')",
                (b"\x12" * 16, user_id, role_id),
            )
            con.commit()
    finally:
        con.close()


def test_migration_seed_matches_the_live_app_catalogue(scratch_db):
    """
    The migration inlines a snapshot of app/models/rbac.py's catalogue (a
    deliberate choice - migrations are historical records). This test is the
    drift guard: it fails the day someone edits the catalogue in one place and
    not the other, which is exactly when a new migration is needed.
    """
    sys.path.insert(0, str(_API_ROOT))
    from app.models.rbac import ALL_PERMISSIONS, PERMISSION_CATALOGUE, ROLE_CATALOGUE, ROLE_PERMISSIONS

    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        seeded_permissions = dict(con.execute("SELECT key, description FROM permissions"))
        seeded_roles = {row[0] for row in con.execute("SELECT key FROM roles")}
        role_id_to_key = dict(con.execute("SELECT id, key FROM roles"))
        perm_id_to_key = dict(con.execute("SELECT id, key FROM permissions"))
        edges = con.execute("SELECT role_id, permission_id FROM role_permissions").fetchall()
    finally:
        con.close()

    # This migration's seed is a historical snapshot. Later DATA migrations
    # extend the live catalogue (e.g. h3c4d5e6f7a8 adds
    # portal_invitations.manage). The drift guard therefore checks that
    # every row this migration seeded still matches the live description and
    # that the seed is a subset of the current catalogue - never that they
    # are byte-identical.
    for key, description in seeded_permissions.items():
        assert PERMISSION_CATALOGUE.get(key) == description, key
    assert set(seeded_permissions) <= set(PERMISSION_CATALOGUE)
    assert set(ALL_PERMISSIONS) == set(PERMISSION_CATALOGUE.keys())
    # v2.28.0: ad3e4f5a6b72 adds portal_super_administrator later - subset, like permissions.
    assert seeded_roles <= set(ROLE_CATALOGUE.keys())

    seeded_role_permissions: dict[str, set[str]] = {key: set() for key in seeded_roles}
    for role_id, permission_id in edges:
        seeded_role_permissions[role_id_to_key[role_id]].add(perm_id_to_key[permission_id])

    for role_key, expected in ROLE_PERMISSIONS.items():
        if role_key not in seeded_role_permissions:
            continue  # role added by a later migration
        # subset, not equality: a later data migration may add an edge
        # (portal_administrator gains portal_invitations.manage in h3…).
        assert seeded_role_permissions[role_key] <= set(expected), role_key


def test_single_alembic_head(scratch_db):
    """
    Exactly one head in the whole chain - not necessarily THIS migration's
    own revision, which stops being the head the moment any later migration
    is added (an expected, normal event, not a defect - matches the general
    pattern used by every other test_migration_*.py::test_single_alembic_head
    in this repo, e.g. test_migration_employee_number.py).
    """
    r = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    result = _alembic("heads", db_path=scratch_db)
    assert result.returncode == 0, result.stderr
    heads = [line for line in result.stdout.splitlines() if "(head)" in line]
    assert len(heads) == 1

    history = _alembic("history", db_path=scratch_db)
    assert history.returncode == 0, history.stderr
    assert _THIS in history.stdout  # this migration is part of the one chain, not orphaned


def test_upgrade_is_idempotent_running_twice_does_not_error(scratch_db):
    first = _alembic("upgrade", _THIS, db_path=scratch_db)
    second = _alembic("upgrade", _THIS, db_path=scratch_db)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    # still exactly one seeded copy of the catalogue - the second upgrade is a
    # true no-op (alembic doesn't re-run a migration already applied)
    assert _count(scratch_db, "permissions") == 16
    assert _count(scratch_db, "roles") == 4
