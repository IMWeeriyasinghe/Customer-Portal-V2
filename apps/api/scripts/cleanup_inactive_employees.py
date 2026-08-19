"""
Standalone maintenance tool: report on, and (with --apply) physically
purge, confirmed-inactive employee projections from a local database.

This is the manual/dry-run counterpart to the automatic purge that now
runs on every verified-complete live sync (app/services/sync/stages.py
purge_confirmed_inactive_employees_stage) - useful for reviewing the
current state of a database before that behavior next runs, for cleaning
up a database that predates this behavior, or for controlled recovery/
troubleshooting. It never runs implicitly (not from app startup, not
from a migration, not from any test fixture) - only when explicitly
invoked.

Never purges an Unknown-status employee (only positively confirmed
Inactive/Terminated rows are eligible) - see app/services/employee_status.py.

Usage (from apps/api, using its venv):
    # Dry run against the real local dev database - review before deciding:
    .venv/Scripts/python.exe scripts/cleanup_inactive_employees.py --database-url sqlite:///./data/dev-live.db

    # Apply, once the report above has been reviewed and approved:
    .venv/Scripts/python.exe scripts/cleanup_inactive_employees.py \
        --database-url sqlite:///./data/dev-live.db --apply

Refuses to --apply (exits non-zero, no writes) if the resulting purge
would exceed --max-purge-count or --max-purge-percent of total stored
employee projections, or if the active roster looks empty/suspicious -
"suspicious mass deletion" protection independent of the sync path.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DEFAULT_MAX_PURGE_COUNT = 200
DEFAULT_MAX_PURGE_PERCENT = 50.0


def _print_report(*, total: int, active: int, confirmed_inactive: int, unknown: int, applied: bool) -> None:
    purge_percent = (confirmed_inactive / total * 100) if total else 0.0
    print(f"Total stored employee projections: {total}")
    print(f"  Active:              {active}")
    print(f"  Confirmed inactive:  {confirmed_inactive}  (Inactive/Terminated - purge-eligible)")
    print(f"  Unknown status:      {unknown}  (excluded from operational UI, NEVER purge-eligible)")
    print(f"Purge would affect {purge_percent:.1f}% of total stored projections.")
    print("APPLIED." if applied else "DRY RUN - no changes made. Re-run with --apply to purge.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--database-url", required=True, help="e.g. sqlite:///./data/dev-live.db")
    parser.add_argument("--apply", action="store_true", help="Actually purge. Default is a dry run (report only).")
    parser.add_argument("--actor-email", default=None, help="Email of the Portal Admin to attribute this run to.")
    parser.add_argument("--max-purge-count", type=int, default=DEFAULT_MAX_PURGE_COUNT)
    parser.add_argument("--max-purge-percent", type=float, default=DEFAULT_MAX_PURGE_PERCENT)
    args = parser.parse_args()

    import os

    os.environ["DATABASE_URL"] = args.database_url

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models.employee import Employee
    from app.models.user import User
    from app.services.employee_cleanup import (
        count_unknown_status_employees,
        find_confirmed_inactive_employees_for_purge,
        purge_inactive_employees,
    )
    from app.services.employee_status import ACTIVE_STATUS_CANONICAL

    engine = create_engine(args.database_url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        total = db.query(Employee).count()
        active = db.query(Employee).filter(Employee.status == ACTIVE_STATUS_CANONICAL).count()
        unknown = count_unknown_status_employees(db)
        targets = find_confirmed_inactive_employees_for_purge(db)

        if not args.apply:
            _print_report(
                total=total, active=active, confirmed_inactive=len(targets), unknown=unknown, applied=False
            )
            return

        if active == 0:
            print("REFUSED: the active roster is empty - this looks like a bad/incomplete database state, "
                  "not a real all-inactive roster. No changes made.")
            sys.exit(1)

        if not targets:
            print("Nothing to purge - no confirmed-inactive employees found.")
            return

        purge_percent = len(targets) / total * 100 if total else 0.0
        if len(targets) > args.max_purge_count or purge_percent > args.max_purge_percent:
            print(
                f"REFUSED: purging {len(targets)} employees ({purge_percent:.1f}% of {total} total) exceeds "
                f"the configured safety threshold (--max-purge-count={args.max_purge_count}, "
                f"--max-purge-percent={args.max_purge_percent}). No changes made. Re-run with a higher "
                "threshold only after reviewing why this is expected."
            )
            sys.exit(1)

        actor = None
        if args.actor_email:
            actor = db.query(User).filter(User.email_normalized == args.actor_email.strip().lower()).first()
        if actor is None:
            actor = db.query(User).filter(User.is_portal_admin.is_(True)).order_by(User.created_at).first()
        if actor is None:
            print("REFUSED: no Portal Admin user exists in this database to attribute the purge audit trail to. "
                  "No changes made.")
            sys.exit(1)

        report = purge_inactive_employees(
            db, employees=targets, actor_user_id=actor.id, actor_note="manual_cleanup_script"
        )
        db.commit()

        _print_report(total=total, active=active, confirmed_inactive=len(targets), unknown=unknown, applied=True)
        print(f"Attributed to: {actor.email} (id={actor.id})")
        print(f"Purged bamboo ids: {report.purged_bamboo_ids}")
        print(
            f"Dependent rows removed - leave_requests: {report.leave_requests_removed}, "
            f"leave_balance_snapshots: {report.leave_balance_snapshots_removed}, "
            f"manager_employee_assignments: {report.manager_employee_assignments_removed}, "
            f"employee_bp_assignments: {report.employee_bp_assignments_removed}, "
            f"employee_client_assignments: {report.employee_client_assignments_removed}"
        )
        print(f"Audit events recorded: {report.audit_events_recorded}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
