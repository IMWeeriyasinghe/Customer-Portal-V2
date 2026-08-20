"""
Controlled live BambooHR -> local Dev database synchronization.

Read-only against BambooHR in every mode (no BambooHR write endpoint is
ever called). Writes, when enabled, go only to a separate, gitignored
SQLite database (apps/api/data/dev-live.db by default) - never the
synthetic role-testing database (apps/api/dev.db) used for authorization
matrix tests.

Usage (from apps/api, using its venv):
    # Migrate the live-data database to the current schema head:
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --migrate-only

    # Connectivity check only (one harmless read call, no report):
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --check

    # Dry run: fetch -> normalize -> validate -> reconciliation report.
    # No SQL writes (the whole transaction is rolled back at the end).
    .venv/Scripts/python.exe scripts/live_bamboo_sync.py --dry-run

    # Live run: writes to the separate dev-live.db only. Requires a
    # resolvable actor (see --actor-email below) - a "successful" live
    # sync must be able to physically purge confirmed-inactive employees
    # (app/services/employee_cleanup.py; AuditEvent.actor_user_id is a
    # mandatory FK), so this script refuses to run --live without one
    # rather than silently completing a sync that leaves inactive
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
import subprocess
import sys
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_API_ROOT))

DEFAULT_DB_PATH = _API_ROOT / "data" / "dev-live.db"


def _fail_missing_config(name: str) -> None:
    print(f"Missing required configuration: {name}. Set it in apps/api/.env (never commit that file).")
    sys.exit(1)


def _run_migrations() -> None:
    repo_root = _API_ROOT.parent.parent
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(_API_ROOT / "alembic.ini"), "upgrade", "head"],
        cwd=str(repo_root),
        check=True,
    )


def _sanitize(text: str, *, api_key: str) -> str:
    if api_key and api_key in text:
        text = text.replace(api_key, "[REDACTED]")
    return text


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
            print(f"--actor-email {actor_email!r} does not match any user in the target database.")
            sys.exit(1)
        return user.id

    admins = db.query(User).filter(User.is_portal_admin.is_(True)).all()
    if len(admins) == 1:
        return admins[0].id
    if not admins:
        print(
            "No Portal Admin user exists in the target database, and no --actor-email was "
            "given - refusing to run --live without a resolvable actor for the purge audit trail."
        )
    else:
        print(
            f"{len(admins)} Portal Admin users exist in the target database - ambiguous. "
            "Pass --actor-email to pick one explicitly."
        )
    sys.exit(1)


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

    db_path = Path(args.db_path).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"

    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()

    if not settings.bamboo_company_domain:
        _fail_missing_config("BAMBOO_COMPANY_DOMAIN")
    if not settings.bamboo_api_key:
        _fail_missing_config("BAMBOO_API_KEY")

    print(f"Target database: {db_path}")

    if args.migrate_only or args.check or args.dry_run or args.live:
        _run_migrations()
        print("Migration: OK (schema at head).")

    if args.migrate_only:
        return

    from app.integrations.bamboo.client import BambooHRClient, BambooHRError

    client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
    try:
        try:
            directory = client.get_directory()
        except BambooHRError as exc:
            print(f"BambooHR connectivity check FAILED: {_sanitize(str(exc), api_key=settings.bamboo_api_key)}")
            sys.exit(1)
        print(f"BambooHR connectivity check OK - directory returned {len(directory)} employee record(s).")

        if args.check:
            return

        from app.core.db import SessionLocal
        from app.integrations.bamboo.source import build_sync_input
        from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, run_full_sync

        db = SessionLocal()
        try:
            actor_user_id = None
            if args.live:
                actor_user_id = _resolve_actor(db, actor_email=args.actor_email)

            sync_input, report = build_sync_input(client, db)

            print("\nReconciliation report (safe aggregates only - no personal data):")
            for key, value in report.as_dict().items():
                print(f"  {key}: {value}")

            mode = MODE_LIVE if args.live else MODE_DRY_RUN
            sync_input.actor_user_id = actor_user_id
            result = run_full_sync(db, sync_input, mode=mode)

            print(f"\nSync run status: {result.status} (mode={result.mode})")
            print("Step results:")
            for step, counts in (result.step_results or {}).items():
                print(f"  {step}: {counts}")

            if result.status != "SUCCESS":
                sanitized = _sanitize(result.sanitized_error or "", api_key=settings.bamboo_api_key)
                print(f"Sanitized error: {sanitized}")
                sys.exit(1)
        finally:
            db.close()
    finally:
        client.close()


if __name__ == "__main__":
    main()
