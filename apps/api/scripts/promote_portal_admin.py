"""
One-time local bootstrap: promote an already-signed-in user to Portal
Admin.

Why this exists as a local script, not an API endpoint or an
auto-promotion rule:
  - The backend remains the sole authority for roles/relationships
    (FLOW.md §5, §21) - this script writes directly to the same database
    the API reads from, using the exact same model, so there is no
    parallel/inconsistent path to admin.
  - It is never reachable over HTTP, so it cannot be used by an
    authenticated non-admin as a privilege-escalation vector - only
    someone with direct local filesystem/database access (a developer
    running this script on their own machine) can invoke it.
  - It never fabricates a user. The target must already have a `users`
    row - i.e. they must have signed in through the real Entra flow (or
    the dev identity bypass) at least once already. This script only
    flips `is_portal_admin`, exactly what an admin's own "grant" action
    would eventually do through the API once a first admin exists.
  - Every promotion is recorded as a normal audit_events row
    (action="user.bootstrap_portal_admin"), so it is visible in the same
    audit history as any other admin action, not a silent backdoor.

Usage (from anywhere, using apps/api's venv):
    apps/api/.venv/Scripts/python.exe apps/api/scripts/promote_portal_admin.py --email you@example.com
    apps/api/.venv/Scripts/python.exe apps/api/scripts/promote_portal_admin.py --email you@example.com --yes  # skip the confirmation prompt

The general, repeatable alternative for *future* admins (once at least
one Portal Admin exists) is the existing portal_preassignments mechanism:
an admin can call `POST /api/v1/admin/preassignments` with
`intended_role="PORTAL_ADMIN"` for a not-yet-registered email, and
`app/services/provisioning.py` activates it automatically on that
person's first Entra login - see that module's `_activate_preassignment`.
This script exists only to bootstrap the very first admin, before any
admin exists to call that endpoint.
"""
import argparse
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.db import SessionLocal  # noqa: E402
from app.models.audit import AuditEvent  # noqa: E402
from app.models.user import User  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Promote an already-signed-in user to Portal Admin (local only).")
    parser.add_argument("--email", required=True, help="Email address the user signed in with (case-insensitive).")
    parser.add_argument("--yes", action="store_true", help="Skip the interactive confirmation prompt.")
    args = parser.parse_args()

    normalized = args.email.strip().lower()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email_normalized == normalized).first()
        if not user:
            print(
                f"No existing user found for {args.email!r}. They must sign in through the portal "
                "(real Entra login, or the dev identity selector) at least once before this script "
                "can promote them - this script never creates a user."
            )
            sys.exit(1)

        if user.is_portal_admin:
            print(f"{user.email} (id={user.id}) is already a Portal Admin. Nothing to do.")
            return

        if not args.yes:
            answer = input(
                f"Promote {user.display_name!r} <{user.email}> (id={user.id}) to Portal Admin? [y/N] "
            ).strip().lower()
            if answer != "y":
                print("Aborted - no changes made.")
                sys.exit(1)

        user.is_portal_admin = True
        db.add(
            AuditEvent(
                actor_user_id=user.id,
                action="user.bootstrap_portal_admin",
                correlation_id=str(uuid.uuid4()),
                target_type="user",
                target_id=str(user.id),
                details={"method": "local_cli_script", "email": user.email},
            )
        )
        db.commit()
        print(f"Done. {user.email} (id={user.id}) is now a Portal Admin.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
