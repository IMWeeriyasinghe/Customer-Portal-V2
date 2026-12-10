"""
CLI schema-migration safety (final identifier requirement, Section 7):
scripts/live_bamboo_sync.py's --check/--dry-run/--live modes must never
run `alembic upgrade` against the real target database - only
--migrate-only may. Tests import the script directly (not via
subprocess) and exercise its pure migration-status/path-safety/backup
functions plus a full --check run against a disposable scratch copy
with BambooHR mocked out (no real network/credentials needed) to prove
the schema is untouched end to end.
"""
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tests._migration_scratch import build_scratch_db

_API_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT_PATH = _API_ROOT / "scripts" / "live_bamboo_sync.py"
# One revision before the employee_number migration. Scratch databases are
# built by migrating an empty file to it and seeding synthetic employees
# (tests/_migration_scratch.py) - never by copying a developer's dev.db,
# which a clean checkout (CI) does not have.
_PRIOR_REVISION = "c9d0e1f2a3b4"


@pytest.fixture(autouse=True)
def _synthetic_bamboo_settings(monkeypatch):
    """The CLI refuses to start without BambooHR settings. Every test here
    replaces the BambooHR client with a fake, so synthetic values are given
    explicitly - never taken from a developer's apps/api/.env (absent in CI)."""
    monkeypatch.setenv("BAMBOO_COMPANY_DOMAIN", "synthetic-test-tenant")
    monkeypatch.setenv("BAMBOO_API_KEY", "synthetic-not-a-key")


@pytest.fixture(autouse=True)
def _restore_database_url_env():
    """
    main() mutates os.environ["DATABASE_URL"] and clears the process-wide
    get_settings() cache - both process-global state. Restored after
    every test in this file so no leakage reaches unrelated tests
    running later in the same pytest session.
    """
    original = os.environ.get("DATABASE_URL")
    yield
    if original is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = original
    from app.core.config import get_settings

    get_settings.cache_clear()


def _load_script():
    spec = importlib.util.spec_from_file_location("live_bamboo_sync_cli", _SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def cli():
    return _load_script()


@pytest.fixture()
def scratch_db(tmp_path):
    return build_scratch_db(tmp_path / "scratch.db", _PRIOR_REVISION)


def _schema_has_employee_number(db_path: Path) -> bool:
    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA table_info(employees)")
        return "employee_number" in {row[1] for row in cur.fetchall()}
    finally:
        con.close()


def test_alembic_head_is_readable_without_a_database_connection(cli):
    head = cli._alembic_head()
    assert head  # a real revision id string, resolved purely from migration scripts on disk


def test_current_revision_is_read_only_and_never_migrates(cli, scratch_db):
    before = _schema_has_employee_number(scratch_db)
    revision = cli._current_revision(scratch_db)
    after = _schema_has_employee_number(scratch_db)

    assert revision == _PRIOR_REVISION  # the scratch database's stamped revision
    assert before == after  # unchanged - purely a read


def test_migration_status_reports_pending_without_migrating(cli, scratch_db):
    current, head, pending = cli._migration_status(scratch_db)

    assert pending is True  # the scratch database predates the employee_number migration
    assert current != head
    assert not _schema_has_employee_number(scratch_db)  # still untouched


def test_migration_status_reports_not_pending_after_a_real_migrate_only_run(cli, scratch_db):
    cli._run_migrations(scratch_db)
    current, head, pending = cli._migration_status(scratch_db)

    assert pending is False
    assert current == head
    assert _schema_has_employee_number(scratch_db)


def test_unsafe_target_path_rejects_outside_the_repository(cli, tmp_path):
    outside = tmp_path / "not_the_repo.db"  # pytest tmp_path is outside the repo tree
    assert cli._is_unsafe_target_path(outside) is True


def test_unsafe_target_path_accepts_a_real_path_inside_the_repository(cli):
    inside = _API_ROOT / "data" / "some_scratch_name.db"
    assert cli._is_unsafe_target_path(inside) is False


def test_unsafe_target_path_rejects_a_bare_drive_root():
    cli = _load_script()
    root_like = Path(_API_ROOT.anchor)
    assert cli._is_unsafe_target_path(root_like) is True


def test_create_backup_produces_a_verified_nonzero_file(cli, scratch_db):
    backup_path = cli._create_backup(scratch_db)

    assert backup_path is not None
    assert backup_path.exists()
    assert backup_path.stat().st_size > 0
    assert backup_path.stat().st_size == scratch_db.stat().st_size


def test_create_backup_returns_none_for_a_not_yet_existing_database(cli, tmp_path):
    never_created = tmp_path / "brand_new.db"
    assert cli._create_backup(never_created) is None


def _fake_bamboo_client(monkeypatch, cli):
    """A fake BambooHRClient returning an empty-but-well-shaped population - no real network/credentials."""
    fake_instance = MagicMock()
    fake_instance.get_directory.return_value = []
    fake_instance.list_employees.return_value = []
    fake_instance.get_custom_report.return_value = []
    fake_instance.get_employee_table.return_value = []
    fake_instance.get_time_off_types.return_value = []
    fake_instance.get_time_off_requests.return_value = []
    fake_instance.get_employee_fields.return_value = {}
    fake_instance.close.return_value = None
    fake_client_cls = MagicMock(return_value=fake_instance)
    monkeypatch.setattr("app.integrations.bamboo.client.BambooHRClient", fake_client_cls)
    return fake_instance


def test_check_mode_never_upgrades_the_real_target(cli, scratch_db, monkeypatch, capsys):
    _fake_bamboo_client(monkeypatch, cli)
    before = _schema_has_employee_number(scratch_db)

    monkeypatch.setattr(sys, "argv", ["live_bamboo_sync.py", "--check", "--db-path", str(scratch_db)])
    cli.main()  # returns normally on success - never raises SystemExit

    assert _schema_has_employee_number(scratch_db) == before  # untouched
    output = capsys.readouterr().out
    assert "Migration pending: YES" in output
    assert "BambooHR connectivity check OK" in output


def test_migrate_only_is_the_only_mode_that_actually_upgrades(cli, monkeypatch):
    # --migrate-only's path-safety check refuses anything outside this
    # repository (see _is_unsafe_target_path), so this specific test
    # needs a scratch file inside the repo tree - unlike every other
    # test here, which correctly uses pytest's own tmp_path.
    in_repo_scratch = _API_ROOT / "data" / "test_migrate_only_scratch.db"
    in_repo_scratch.unlink(missing_ok=True)
    build_scratch_db(in_repo_scratch, _PRIOR_REVISION)
    assert _schema_has_employee_number(in_repo_scratch) is False
    try:
        monkeypatch.setattr(
            sys, "argv", ["live_bamboo_sync.py", "--migrate-only", "--db-path", str(in_repo_scratch)]
        )
        cli.main()

        assert _schema_has_employee_number(in_repo_scratch) is True
        backups = list(in_repo_scratch.parent.glob(f"{in_repo_scratch.name}.bak_*"))
        assert len(backups) == 1
        assert backups[0].stat().st_size > 0
    finally:
        in_repo_scratch.unlink(missing_ok=True)
        for backup in _API_ROOT.glob(f"data/{in_repo_scratch.name}.bak_*"):
            backup.unlink(missing_ok=True)


def test_migrate_only_refuses_a_target_outside_the_repository(cli, scratch_db, monkeypatch):
    before = _schema_has_employee_number(scratch_db)

    monkeypatch.setattr(sys, "argv", ["live_bamboo_sync.py", "--migrate-only", "--db-path", str(scratch_db)])
    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert _schema_has_employee_number(scratch_db) == before  # untouched


def test_live_mode_refuses_when_migration_is_pending(cli, scratch_db, monkeypatch, capsys):
    _fake_bamboo_client(monkeypatch, cli)
    before = _schema_has_employee_number(scratch_db)

    monkeypatch.setattr(sys, "argv", ["live_bamboo_sync.py", "--live", "--db-path", str(scratch_db)])
    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 1
    assert _schema_has_employee_number(scratch_db) == before  # still untouched - refused before any write
    assert "refusing to run --live" in capsys.readouterr().out


def test_dry_run_with_pending_migration_previews_a_disposable_copy_never_the_real_target(
    cli, scratch_db, monkeypatch, capsys
):
    """
    Regression test for a real bug found while smoke-testing this
    script: the preview path must connect to the disposable copy's
    engine, never a stale app.core.db.SessionLocal singleton left bound
    to whatever database happened to be active the first time
    app.core.db was imported in this process.
    """
    _fake_bamboo_client(monkeypatch, cli)
    before = _schema_has_employee_number(scratch_db)
    assert before is False  # the scratch database starts pending

    monkeypatch.setattr(sys, "argv", ["live_bamboo_sync.py", "--dry-run", "--db-path", str(scratch_db)])
    cli.main()  # must not raise - the disposable copy is migrated and used successfully

    output = capsys.readouterr().out
    assert "disposable migrated COPY" in output
    assert "Sync run status: SUCCESS" in output
    assert _schema_has_employee_number(scratch_db) is False  # the REAL target is still untouched


def test_exactly_one_mode_flag_is_required(cli, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["live_bamboo_sync.py"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1

    monkeypatch.setattr(sys, "argv", ["live_bamboo_sync.py", "--check", "--live"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
