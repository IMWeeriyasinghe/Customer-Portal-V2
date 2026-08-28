"""
Controlled live BambooHR -> local Dev database synchronization.

Read-only against BambooHR in every mode (no BambooHR write endpoint is
ever called). Writes, when enabled, go only to a separate, gitignored
SQLite database (apps/api/data/dev-live.db by default) - never the
synthetic role-testing database (apps/api/dev.db) used for authorization
matrix tests.

Schema-migration safety (corrected - a check or dry run must never
modify the database schema):
  --check         Read-only. Never runs `alembic upgrade`. Reports the
                   target database's current revision, this codebase's
                   expected head, and whether a migration is pending.
  --dry-run       Never runs `alembic upgrade` against the real target.
                   If the target is already at head, previews directly
                   against it (still writes nothing - DRY_RUN mode
                   rolls back the whole transaction). If a migration is
                   pending, previews against a disposable temp copy of
                   the target file instead (migrated, used, then
                   deleted) - the real target file is never touched.
  --live          Never auto-migrates. Refuses to run at all if the
                   target isn't already at head - never combines an
                   unreviewed migration with a live synchronization.
                   Still requires a resolvable audit actor (see
                   --actor-email below).
  --migrate-only  The ONLY mode that runs `alembic upgrade head` against
                   the real target. Prints the exact resolved target
                   path, refuses an unsafe-looking path, creates a
                   timestamped backup of the target file first (if it
                   already exists) and verifies the backup is nonzero
                   bytes, then migrates. Never touches BambooHR.

Usage (from apps/api, using its venv):
    # The only command that changes the target database's schema:
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --migrate-only

    # Read-only migration-state + BambooHR connectivity check:
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --check

    # Read-only preview (disposable copy used automatically if a
    # migration is pending; no SQL writes to the real target either way):
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --dry-run

    # Live run: writes to the separate dev-live.db only. Requires the
    # target to already be at head (run --migrate-only first if not)
    # and a resolvable actor (see --actor-email below) - a "successful"
    # live sync must be able to physically purge confirmed-inactive
    # employees (app/services/employee_cleanup.py; AuditEvent.actor_user_id
    # is a mandatory FK), so this script refuses to run --live without
    # one rather than silently completing a sync that leaves inactive
    # employees behind.
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --live

    # --live with an explicit actor (required when the target database
    # has zero or more than one Portal Admin user, since this script
    # never guesses which one to attribute the purge to):
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --live --actor-email admin@example.com

BAMBOO_COMPANY_DOMAIN and BAMBOO_API_KEY are read from apps/api/.env
(gitignored). This script never prints, logs, or writes either value -
see _sanitize(), applied to every piece of BambooHR-derived error text
before it reaches stdout.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = _API_ROOT.parent.parent
sys.path.insert(0, str(_API_ROOT))

DEFAULT_DB_PATH = _API_ROOT / "data" / "dev-live.db"


def _fail_missing_config(name: str) -> None:
    print(f"Missing required configuration: {name}. Set it in apps/api/.env (never commit that file).")
    sys.exit(1)


def _fail(message: str) -> None:
    print(message)
    sys.exit(1)


def _alembic_head() -> str:
    """This codebase's expected schema head, read from the migration scripts themselves (no DB access)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(_API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_REPO_ROOT / "database" / "migrations"))
    script = ScriptDirectory.from_config(config)
    return script.get_current_head()


def _current_revision(db_path: Path) -> str | None:
    """
    The target database's current Alembic revision, read directly and
    read-only (a plain SELECT against alembic_version) - never opens a
    migration context that could apply anything. None if the database
    has no alembic_version table at all (never migrated, or brand new).
    """
    import sqlite3

    if not db_path.exists():
        return None
    con = sqlite3.connect(str(db_path))
    try:
        cur = con.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'")
        if not cur.fetchone():
            return None
        cur.execute("SELECT version_num FROM alembic_version LIMIT 1")
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        con.close()


def _migration_status(db_path: Path) -> tuple[str | None, str, bool]:
    """Returns (current_revision, expected_head, is_pending) - entirely read-only."""
    current = _current_revision(db_path)
    head = _alembic_head()
    return current, head, current != head


def _print_migration_status(db_path: Path) -> tuple[str | None, str, bool]:
    current, head, pending = _migration_status(db_path)
    print(f"Target database: {db_path}")
    print(f"Current revision: {current or '(none - not yet migrated)'}")
    print(f"Expected head:    {head}")
    print(f"Migration pending: {'YES' if pending else 'no'}")
    return current, head, pending


def _run_migrations(db_path: Path) -> None:
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(_API_ROOT / "alembic.ini"), "upgrade", "head"],
        cwd=str(_REPO_ROOT),
        check=True,
    )


def _sanitize(text: str, *, api_key: str) -> str:
    if api_key and api_key in text:
        text = text.replace(api_key, "[REDACTED]")
    return text


def _is_unsafe_target_path(db_path: Path) -> bool:
    """
    Refuses an obviously-wrong migration target: outside this repository
    entirely, or a filesystem/drive root (an empty/near-empty path that
    could only be a mistake, never a real dev-database file). Deliberately
    conservative - this is a narrow, mechanical check, not a guess at
    intent; anything inside the repo with a real filename is accepted.
    """
    try:
        resolved = db_path.resolve()
    except OSError:
        return True
    if not resolved.name or str(resolved) == resolved.anchor:  # a bare drive/filesystem root, never a real file
        return True
    try:
        resolved.relative_to(_REPO_ROOT.resolve())
    except ValueError:
        return True
    return False


def _create_backup(db_path: Path) -> Path | None:
    """
    Timestamped backup of the target file before --migrate-only ever
    runs `alembic upgrade`, mirroring the same manual backup pattern
    used for every prior migration against dev.db/dev-live.db this
    project. Returns None (no backup needed/possible) only when the
    target file doesn't exist yet (a brand-new database has nothing to
    back up). Verifies the backup is nonzero bytes before proceeding.
    """
    if not db_path.exists():
        return None
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.with_name(f"{db_path.name}.bak_{timestamp}")
    shutil.copy2(db_path, backup_path)
    if not backup_path.exists() or backup_path.stat().st_size == 0:
        _fail(f"Backup verification FAILED ({backup_path}) - refusing to migrate without a verified backup.")
    print(f"Backup created and verified: {backup_path} ({backup_path.stat().st_size} bytes)")
    return backup_path


def _resolve_actor(db, *, actor_email: str | None):
    """
    Required for --live: a resolvable portal User to attribute the
    inactive-employee purge to (AuditEvent.actor_user_id is a mandatory
    FK - see app/services/employee_cleanup.py). Never guesses: an
    explicit --actor-email must match exactly one user, and the
    zero-argument fallback only succeeds when there is exactly one
    Portal Admin in the target database. Any other case exits rather
    than silently running a "successful" sync that can't purge (which
    would leave confirmed-inactive employees behind, violating the
    active-employees-only invariant).
    """
    from app.models.user import User

    if actor_email:
        normalized = actor_email.strip().lower()
        user = db.query(User).filter(User.email_normalized == normalized).first()
        if not user:
            _fail(f"--actor-email {actor_email!r} does not match any user in the target database.")
        return user.id

    admins = db.query(User).filter(User.is_portal_admin.is_(True)).all()
    if len(admins) == 1:
        return admins[0].id
    if not admins:
        _fail(
            "No Portal Admin user exists in the target database, and no --actor-email was "
            "given - refusing to run --live without a resolvable actor for the purge audit trail."
        )
    else:
        _fail(
            f"{len(admins)} Portal Admin users exist in the target database - ambiguous. "
            "Pass --actor-email to pick one explicitly."
        )
    return None  # unreachable - _fail always exits


def _run_preview_or_live(*, db_path: Path, mode: str, actor_email: str | None) -> None:
    """
    mode is MODE_DRY_RUN or MODE_LIVE (app/services/sync/orchestrator.py).
    Connects to db_path exactly as-is - never migrates it. Caller is
    responsible for ensuring db_path is actually at head first (or is a
    disposable copy that was migrated on purpose).
    """
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()

    from app.integrations.bamboo.client import BambooHRClient, BambooHRError

    client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
    try:
        try:
            directory = client.get_directory()
        except BambooHRError as exc:
            _fail(f"BambooHR connectivity check FAILED: {_sanitize(str(exc), api_key=settings.bamboo_api_key)}")
        print(f"BambooHR connectivity check OK - directory returned {len(directory)} employee record(s).")

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from app.integrations.bamboo.source import build_sync_input
        from app.services.sync.orchestrator import MODE_LIVE, run_full_sync

        # A fresh engine/session bound explicitly to db_path, never
        # app.core.db's module-level SessionLocal - that singleton binds
        # its engine once, at whichever DATABASE_URL was active the
        # FIRST time app.core.db was imported in this process, and
        # Python's module cache means a later os.environ["DATABASE_URL"]
        # change here would silently be ignored by an already-imported
        # SessionLocal (a real bug this script must never risk: the
        # --dry-run disposable-copy path connects to a second, different
        # database within the same process run).
        engine = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
        session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

        db = session_factory()
        try:
            actor_user_id = None
            if mode == MODE_LIVE:
                actor_user_id = _resolve_actor(db, actor_email=actor_email)

            sync_input, report = build_sync_input(client, db)

            print("\nReconciliation report (safe aggregates only - no personal data):")
            for key, value in report.as_dict().items():
                print(f"  {key}: {value}")

            sync_input.actor_user_id = actor_user_id
            sync_input.derived_access_reconcile_enabled = settings.derived_access_sync_reconcile_enabled
            result = run_full_sync(db, sync_input, mode=mode)

            print(f"\nSync run status: {result.status} (mode={result.mode})")
            print("Step results:")
            for step, counts in (result.step_results or {}).items():
                print(f"  {step}: {counts}")

            if result.status != "SUCCESS":
                sanitized = _sanitize(result.sanitized_error or "", api_key=settings.bamboo_api_key)
                _fail(f"Sanitized error: {sanitized}")
        finally:
            db.close()
            engine.dispose()
    finally:
        client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--migrate-only", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--actor-email",
        default=None,
        help=(
            "Portal user to attribute a --live run's inactive-employee purge to. "
            "If omitted, the script uses the sole Portal Admin user in the target "
            "database if there is exactly one; otherwise --live fails rather than guessing."
        ),
    )
    args = parser.parse_args()

    modes_selected = sum([args.migrate_only, args.check, args.dry_run, args.live])
    if modes_selected != 1:
        _fail("Exactly one of --migrate-only, --check, --dry-run, --live is required.")

    db_path = Path(args.db_path).resolve()

    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    if not settings.bamboo_company_domain:
        _fail_missing_config("BAMBOO_COMPANY_DOMAIN")
    if not settings.bamboo_api_key:
        _fail_missing_config("BAMBOO_API_KEY")

    if args.migrate_only:
        print(f"Resolved migration target: {db_path}")
        if _is_unsafe_target_path(db_path):
            _fail(f"Refusing: {db_path} is outside this repository or an unsafe-looking path.")
        db_path.parent.mkdir(parents=True, exist_ok=True)
        _create_backup(db_path)
        _current, _head, pending = _print_migration_status(db_path)
        if not pending:
            print("Already at head - nothing to migrate.")
            return
        _run_migrations(db_path)
        print("Migration: OK (schema at head).")
        return

    if args.check:
        _print_migration_status(db_path)
        from app.integrations.bamboo.client import BambooHRClient, BambooHRError

        client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
        try:
            directory = client.get_directory()
            print(f"BambooHR connectivity check OK - directory returned {len(directory)} employee record(s).")
        except BambooHRError as exc:
            _fail(f"BambooHR connectivity check FAILED: {_sanitize(str(exc), api_key=settings.bamboo_api_key)}")
        finally:
            client.close()
        return

    if args.dry_run:
        _current, _head, pending = _print_migration_status(db_path)
        if not pending:
            _run_preview_or_live(db_path=db_path, mode=_dry_run_mode(), actor_email=None)
            return
        print("Migration pending - previewing against a disposable migrated COPY, not the real target.")
        with tempfile.TemporaryDirectory() as tmp_dir:
            disposable = Path(tmp_dir) / "dry_run_preview.db"
            if db_path.exists():
                shutil.copy2(db_path, disposable)
            _run_migrations(disposable)
            print(f"Disposable copy migrated OK: {disposable} (never the real target).")
            _run_preview_or_live(db_path=disposable, mode=_dry_run_mode(), actor_email=None)
        # Restore the real target's DATABASE_URL association for any
        # further use in-process (defensive - this script exits right
        # after, but never leave the disposable path "live").
        os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        return

    if args.live:
        _current, _head, pending = _print_migration_status(db_path)
        if pending:
            _fail(
                "Migration pending - refusing to run --live with an unreviewed schema change. "
                "Run --migrate-only first, then retry --live."
            )
        _run_preview_or_live(db_path=db_path, mode=_live_mode(), actor_email=args.actor_email)
        return


def _dry_run_mode() -> str:
    from app.services.sync.orchestrator import MODE_DRY_RUN

    return MODE_DRY_RUN


def _live_mode() -> str:
    from app.services.sync.orchestrator import MODE_LIVE

    return MODE_LIVE


if __name__ == "__main__":
    main()
