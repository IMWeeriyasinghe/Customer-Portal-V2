"""
v2.10.0 migrations: o1e2f3a4b5c6 (schema - portal_preassignment_team_exclusions),
p2f3a4b5c6d7 (permission seed), q3a4b5c6d7e8 (legacy-grant backfill) -
upgrade/downgrade against a disposable scratch database, mirroring
test_migration_backfill_portal_administrator.py's established pattern.
"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

_API_ROOT = Path(__file__).resolve().parents[1]
_PRIOR_SCHEMA = "n0d1e2f3a4b5"
_SCHEMA = "o1e2f3a4b5c6"
_SEED = "p2f3a4b5c6d7"
_BACKFILL = "q3a4b5c6d7e8"

_USER_LEGACY_TEAM = "0" * 32
_USER_LEGACY_ACCESS = "1" * 32
_USER_NO_LEGACY = "2" * 32
_PRE_EXISTING_GRANT_ID = "f" * 32
_PREASSIGNMENT_ID = "3" * 32
_EMPLOYEE_ID = "4" * 32


def _alembic(*args: str, db_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(_API_ROOT),
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
        capture_output=True,
        text=True,
        timeout=120,
    )


def _insert_user(con, *, id_hex: str, email: str) -> None:
    con.execute(
        "INSERT INTO users (id, entra_object_id, email, email_normalized, display_name, "
        "is_portal_admin, is_active, needs_derived_reconcile, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, 'Name', 0, 1, 0, '2026-01-01', '2026-01-01')",
        (id_hex, f"oid-{id_hex}", email, email),
    )


@pytest.fixture()
def scratch_db(tmp_path) -> Path:
    db = tmp_path / "scratch.db"
    r = _alembic("upgrade", _PRIOR_SCHEMA, db_path=db)
    assert r.returncode == 0, r.stderr
    return db


# --------------------------------------------------------------------------- #
# o1e2f3a4b5c6 - schema                                                      #
# --------------------------------------------------------------------------- #


def test_schema_upgrade_creates_empty_table(scratch_db):
    r = _alembic("upgrade", _SCHEMA, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        count = con.execute("SELECT COUNT(*) FROM portal_preassignment_team_exclusions").fetchone()[0]
        cols = {row[1] for row in con.execute("PRAGMA table_info(portal_preassignment_team_exclusions)")}
    finally:
        con.close()
    assert count == 0  # Required behaviour: no existing scope changes on deploy.
    assert {
        "id",
        "portal_preassignment_id",
        "employee_id",
        "status",
        "reason",
        "created_by_user_id",
        "restored_by_user_id",
        "restored_at",
    } <= cols


def test_schema_downgrade_drops_table_cleanly(scratch_db):
    assert _alembic("upgrade", _SCHEMA, db_path=scratch_db).returncode == 0
    r = _alembic("downgrade", _PRIOR_SCHEMA, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()
    assert "portal_preassignment_team_exclusions" not in tables


# --------------------------------------------------------------------------- #
# p2f3a4b5c6d7 - permission seed                                             #
# --------------------------------------------------------------------------- #

_NEW_KEYS = (
    "access_lookup.view",
    "team_assignments.view",
    "team_assignments.manage_assignments",
    "team_assignments.manage_exclusions",
)


def test_seed_inserts_exactly_the_four_new_keys_and_admin_edges(scratch_db):
    r = _alembic("upgrade", _SEED, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        keys = {
            row[0] for row in con.execute("SELECT [key] FROM permissions WHERE [key] IN (?, ?, ?, ?)", _NEW_KEYS)
        }
        admin_role_id = con.execute("SELECT id FROM roles WHERE [key] = 'portal_administrator'").fetchone()[0]
        edge_count = con.execute(
            "SELECT COUNT(*) FROM role_permissions WHERE role_id = ? AND permission_id IN "
            "(SELECT id FROM permissions WHERE [key] IN (?, ?, ?, ?))",
            (admin_role_id, *_NEW_KEYS),
        ).fetchone()[0]
    finally:
        con.close()
    assert keys == set(_NEW_KEYS)
    assert edge_count == 4


def test_seed_downgrade_removes_only_these_four_keys(scratch_db):
    assert _alembic("upgrade", _SEED, db_path=scratch_db).returncode == 0
    r = _alembic("downgrade", _SCHEMA, db_path=scratch_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(scratch_db)
    try:
        remaining = con.execute(
            "SELECT COUNT(*) FROM permissions WHERE [key] IN (?, ?, ?, ?)", _NEW_KEYS
        ).fetchone()[0]
        # access.manage / team_assignments.manage etc. untouched.
        still_there = con.execute(
            "SELECT COUNT(*) FROM permissions WHERE [key] = 'team_assignments.manage'"
        ).fetchone()[0]
    finally:
        con.close()
    assert remaining == 0
    assert still_there == 1


# --------------------------------------------------------------------------- #
# q3a4b5c6d7e8 - legacy-grant backfill                                       #
# --------------------------------------------------------------------------- #


def _insert_legacy_grant(con, *, user_id: str, permission_key: str, grant_id: str) -> None:
    con.execute(
        "INSERT INTO user_permission_grants "
        "(id, created_at, updated_at, user_id, permission_key, granted_by_user_id, granted_at, "
        "revoked_by_user_id, revoked_at, reason) "
        "VALUES (?, '2020-01-01', '2020-01-01', ?, ?, NULL, '2020-01-01', NULL, NULL, 'pre-existing')",
        (grant_id, user_id, permission_key),
    )


@pytest.fixture()
def seeded_db(scratch_db) -> Path:
    r = _alembic("upgrade", _SEED, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    return scratch_db


def test_backfill_grants_team_assignments_targets_for_a_legacy_holder(seeded_db):
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_LEGACY_TEAM, email="legacy-team@example.com")
    _insert_legacy_grant(
        con, user_id=_USER_LEGACY_TEAM, permission_key="team_assignments.manage", grant_id="a" * 32
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _BACKFILL, db_path=seeded_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(seeded_db)
    try:
        keys = {
            row[0]
            for row in con.execute(
                "SELECT permission_key FROM user_permission_grants WHERE user_id = ? AND revoked_at IS NULL",
                (_USER_LEGACY_TEAM,),
            )
        }
    finally:
        con.close()
    assert keys == {
        "team_assignments.manage",
        "team_assignments.view",
        "team_assignments.manage_assignments",
        "team_assignments.manage_exclusions",
    }


def test_backfill_grants_access_manage_targets_for_a_legacy_holder(seeded_db):
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_LEGACY_ACCESS, email="legacy-access@example.com")
    _insert_legacy_grant(con, user_id=_USER_LEGACY_ACCESS, permission_key="access.manage", grant_id="b" * 32)
    con.commit()
    con.close()

    r = _alembic("upgrade", _BACKFILL, db_path=seeded_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(seeded_db)
    try:
        keys = {
            row[0]
            for row in con.execute(
                "SELECT permission_key FROM user_permission_grants WHERE user_id = ? AND revoked_at IS NULL",
                (_USER_LEGACY_ACCESS,),
            )
        }
    finally:
        con.close()
    assert keys == {
        "access.manage",
        "access_users.view",
        "access_users.manage",
        "access_relationships.view",
        "access_relationships.manage",
        "access_effective.view",
        "preassignments.view",
        "preassignments.manage",
        "access_lookup.view",
    }


def test_backfill_never_touches_a_user_with_no_legacy_grant(seeded_db):
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_NO_LEGACY, email="no-legacy@example.com")
    con.commit()
    con.close()

    r = _alembic("upgrade", _BACKFILL, db_path=seeded_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(seeded_db)
    try:
        count = con.execute(
            "SELECT COUNT(*) FROM user_permission_grants WHERE user_id = ?", (_USER_NO_LEGACY,)
        ).fetchone()[0]
    finally:
        con.close()
    assert count == 0


def test_backfill_never_overwrites_an_administrator_created_grant_for_the_same_target_key(seeded_db):
    """
    A user who already holds team_assignments.manage AND an independently,
    administrator-created ACTIVE grant of team_assignments.view (its own
    granted_by_user_id + reason) must keep that grant exactly as-is - the
    migration's insert-or-reactivate upsert must treat an existing ACTIVE
    row as a true no-op (see the migration's own docstring).
    """
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_LEGACY_TEAM, email="legacy-team@example.com")
    _insert_legacy_grant(
        con, user_id=_USER_LEGACY_TEAM, permission_key="team_assignments.manage", grant_id="a" * 32
    )
    con.execute(
        "INSERT INTO user_permission_grants "
        "(id, created_at, updated_at, user_id, permission_key, granted_by_user_id, granted_at, "
        "revoked_by_user_id, revoked_at, reason) "
        "VALUES (?, '2020-01-01', '2020-01-01', ?, 'team_assignments.view', ?, '2020-01-01', NULL, NULL, "
        "'administrator-created, independent of this migration')",
        (_PRE_EXISTING_GRANT_ID, _USER_LEGACY_TEAM, _USER_LEGACY_TEAM),
    )
    con.commit()
    con.close()

    r = _alembic("upgrade", _BACKFILL, db_path=seeded_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(seeded_db)
    try:
        row = con.execute(
            "SELECT id, granted_by_user_id, reason FROM user_permission_grants "
            "WHERE user_id = ? AND permission_key = 'team_assignments.view'",
            (_USER_LEGACY_TEAM,),
        ).fetchone()
    finally:
        con.close()
    assert row is not None
    assert row[0] == _PRE_EXISTING_GRANT_ID  # untouched - the same row, not replaced
    assert row[1] == _USER_LEGACY_TEAM  # granted_by_user_id preserved, not nulled out
    assert row[2] == "administrator-created, independent of this migration"


def test_backfill_is_idempotent_on_rerun(seeded_db):
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_LEGACY_TEAM, email="legacy-team@example.com")
    _insert_legacy_grant(
        con, user_id=_USER_LEGACY_TEAM, permission_key="team_assignments.manage", grant_id="a" * 32
    )
    con.commit()
    con.close()

    assert _alembic("upgrade", _BACKFILL, db_path=seeded_db).returncode == 0
    assert _alembic("upgrade", _BACKFILL, db_path=seeded_db).returncode == 0  # alembic no-ops the re-run

    con = sqlite3.connect(seeded_db)
    try:
        count = con.execute(
            "SELECT COUNT(*) FROM user_permission_grants WHERE user_id = ?", (_USER_LEGACY_TEAM,)
        ).fetchone()[0]
    finally:
        con.close()
    assert count == 4  # the legacy grant itself + the 3 backfilled targets, no duplicates


def test_downgrade_removes_only_rows_this_migration_provably_created(seeded_db):
    """
    downgrade() must remove the 3 system-attributed backfilled rows but
    NEVER the legacy grant itself, and NEVER a pre-existing administrator-
    created grant for one of the same target keys (identified by
    granted_by_user_id IS NULL + the exact reason prefix - see migration
    docstring).
    """
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_LEGACY_TEAM, email="legacy-team@example.com")
    _insert_legacy_grant(
        con, user_id=_USER_LEGACY_TEAM, permission_key="team_assignments.manage", grant_id="a" * 32
    )
    # An administrator-created grant for one of the backfill's OWN target
    # keys, predating this migration, with a real granted_by_user_id - must
    # survive the downgrade untouched.
    con.execute(
        "INSERT INTO user_permission_grants "
        "(id, created_at, updated_at, user_id, permission_key, granted_by_user_id, granted_at, "
        "revoked_by_user_id, revoked_at, reason) "
        "VALUES (?, '2020-01-01', '2020-01-01', ?, 'team_assignments.manage_exclusions', ?, '2020-01-01', "
        "NULL, NULL, 'administrator-created, independent of this migration')",
        (_PRE_EXISTING_GRANT_ID, _USER_NO_LEGACY, _USER_LEGACY_TEAM),
    )
    _insert_user(con, id_hex=_USER_NO_LEGACY, email="no-legacy@example.com")
    con.commit()
    con.close()

    assert _alembic("upgrade", _BACKFILL, db_path=seeded_db).returncode == 0
    r = _alembic("downgrade", _SEED, db_path=seeded_db)
    assert r.returncode == 0, r.stderr

    con = sqlite3.connect(seeded_db)
    try:
        legacy_team_still_held = con.execute(
            "SELECT COUNT(*) FROM user_permission_grants "
            "WHERE user_id = ? AND permission_key = 'team_assignments.manage'",
            (_USER_LEGACY_TEAM,),
        ).fetchone()[0]
        backfilled_targets_remaining = con.execute(
            "SELECT COUNT(*) FROM user_permission_grants WHERE user_id = ? AND permission_key IN "
            "('team_assignments.view', 'team_assignments.manage_assignments')",
            (_USER_LEGACY_TEAM,),
        ).fetchone()[0]
        admin_created_row = con.execute(
            "SELECT id FROM user_permission_grants WHERE id = ?", (_PRE_EXISTING_GRANT_ID,)
        ).fetchone()
    finally:
        con.close()
    assert legacy_team_still_held == 1  # the legacy grant is NEVER auto-revoked
    assert backfilled_targets_remaining == 0  # the system-attributed backfill rows are gone
    assert admin_created_row is not None  # the administrator-created grant for the same key family survives


def test_single_alembic_head(scratch_db):
    """
    Guards against a forked migration chain. Deliberately does NOT assert
    which specific revision the head is - `alembic heads` always reports
    the whole migrations directory's current head regardless of what was
    upgraded to, so pinning a literal revision here would go stale (and
    force an edit to this unrelated v2.10.0 test file) every time any
    later migration extends the chain - e.g. r4e5f6a7b8c9 (2.13.0 Entra
    directory sync state), added after this test was written. The
    durable invariant worth protecting permanently is "exactly one head,
    no fork" - not which revision currently holds that position.
    """
    r = _alembic("upgrade", _BACKFILL, db_path=scratch_db)
    assert r.returncode == 0, r.stderr
    result = _alembic("heads", db_path=scratch_db)
    assert result.returncode == 0, result.stderr
    heads = [line for line in result.stdout.splitlines() if "(head)" in line]
    assert len(heads) == 1


def test_upgrade_downgrade_upgrade_round_trip(seeded_db):
    con = sqlite3.connect(seeded_db)
    _insert_user(con, id_hex=_USER_LEGACY_TEAM, email="legacy-team@example.com")
    _insert_legacy_grant(
        con, user_id=_USER_LEGACY_TEAM, permission_key="team_assignments.manage", grant_id="a" * 32
    )
    con.commit()
    con.close()

    assert _alembic("upgrade", _BACKFILL, db_path=seeded_db).returncode == 0
    assert _alembic("downgrade", _SEED, db_path=seeded_db).returncode == 0
    assert _alembic("upgrade", _BACKFILL, db_path=seeded_db).returncode == 0

    con = sqlite3.connect(seeded_db)
    try:
        count = con.execute(
            "SELECT COUNT(*) FROM user_permission_grants WHERE user_id = ?", (_USER_LEGACY_TEAM,)
        ).fetchone()[0]
    finally:
        con.close()
    assert count == 4
