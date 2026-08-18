"""
Development-only identity bypass (explicit local-testing requirement).

Structurally impossible to enable outside a `dev` deployment: every
function here is gated by a literal `settings.environment == "dev"` check
against the server's own deployment configuration — never by a client-
supplied header, query string, or cookie value. FLOW.md §14 requires "No
debug bypass, mock authentication... works in UAT/Prod"; this satisfies
that by making the bypass read the *server's* environment, which is set
once at deploy time and is exactly the same fail-closed mechanism that
already makes Entra config mandatory in uat/prod (app/core/config.py).

An operator would have to explicitly deploy UAT/Prod with
`ENVIRONMENT=dev` to enable this — which is already a fatal
misconfiguration for entirely unrelated reasons (it also disables the
Entra-required fail-closed validation and permits a SQLite database), so
there is no path by which a UAT/Prod deployment can end up with this
bypass active while otherwise looking correctly configured.
"""
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.user import User

DEV_USER_HEADER = "X-Dev-User-Email"


def is_dev_auth_available(settings: Settings) -> bool:
    return settings.environment == "dev"


def resolve_dev_user(db: Session, *, settings: Settings, email: str | None) -> User | None:
    """
    Returns the seeded User matching `email`, or None if dev auth isn't
    available (wrong environment) or no such user exists. Never creates a
    user — the dev selector only ever picks among already-seeded
    identities, so it can't be used to fabricate an arbitrary account.
    """
    if not is_dev_auth_available(settings):
        return None
    if not email:
        return None
    normalized = email.strip().lower()
    return db.query(User).filter(User.email_normalized == normalized).first()
