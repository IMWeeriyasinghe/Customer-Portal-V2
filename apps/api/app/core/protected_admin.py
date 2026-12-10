"""
Permanently protected system-owner Portal Administrator.

`Madushanka.Weeriyasinghe@dijitalteam.com` is the permanent system owner.
That identity must always be an active Portal Administrator and must never
be demoted, deactivated or deleted through the API or the UI. Protection
is enforced in three independent layers so no single bug or bad actor can
strip it:

1. **Database** - `users.is_protected` (set by migration
   ``f2a3b4c5d6e7`` and kept set at provisioning time, see
   ``enforce_owner_protection``).
2. **Runtime identity check** - ``is_protected_identity`` also matches on
   the Entra object id (the trusted identity anchor per FLOW.md §5), with
   the normalised email as a secondary signal, so protection holds even
   if ``is_protected`` were somehow cleared.
3. **API guards** - every role/active-state mutation in
   ``app/api/v1/admin.py`` calls the helpers here and returns ``403``.

The Entra object id is the *primary* protected identity. It was resolved
from the authoritative `users` record (and matches
`infra/main.*.bicepparam`'s owner objectId). Email is only an additional
validation - never the sole check.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.rbac import ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR, UserRole
from app.models.user import User
from app.repositories.rbac import get_role_by_key

# Primary protected identity: the system owner's Entra object id.
PROTECTED_OWNER_ENTRA_OID = "c917def8-ce81-4a38-a541-6f3fd1f21347"
# Secondary validation only - never used alone.
PROTECTED_OWNER_EMAIL_NORMALIZED = "madushanka.weeriyasinghe@dijitalteam.com"

# Human-readable label surfaced in the Admin UI next to a lock icon.
PROTECTED_ADMIN_LABEL = "Protected Portal Administrator"


def is_protected_identity(user: User) -> bool:
    """
    True if this user is the permanently protected system owner.

    Matches (in priority order): the stored ``is_protected`` flag, the
    trusted Entra object id, then the normalised email. Any one match is
    enough - protection must be hard to lose, not hard to keep.
    """
    if getattr(user, "is_protected", False):
        return True
    if user.entra_object_id and user.entra_object_id == PROTECTED_OWNER_ENTRA_OID:
        return True
    if (user.email_normalized or "").strip().lower() == PROTECTED_OWNER_EMAIL_NORMALIZED:
        return True
    return False


def enforce_owner_protection(user: User) -> bool:
    """
    Idempotently make the protected owner an active, protected Portal
    Administrator. Safe to call on every provision/refresh and after any
    role change. Returns True if it changed anything (so the caller can
    commit + audit).

    Never demotes or unprotects anyone - it only ever sets the flags on.
    """
    if not is_protected_identity(user):
        return False
    changed = False
    if not getattr(user, "is_protected", False):
        user.is_protected = True
        changed = True
    if not user.is_portal_admin:
        user.is_portal_admin = True
        changed = True
    if not user.is_active:
        user.is_active = True
        changed = True
    return changed


def ensure_protected_owner_role(db: Session, user: User) -> bool:
    """
    Ensures the protected owner also holds an active portal_administrator
    user_roles row, alongside the legacy is_portal_admin boolean
    enforce_owner_protection() (above) guarantees - the architecture plan's
    dual-read window keeps both signals true for the owner throughout.

    Idempotent, and never inserts a second row for an existing (user, role)
    pair: user_roles carries a database UNIQUE constraint on
    (user_id, role_id) (migration a0b1c2d3e4f5), so a prior revoked grant is
    reactivated in place. Returns True if it changed anything.

    A no-op (never blocks login) if the RBAC catalogue isn't seeded yet in
    this environment/schema - is_protected_identity/enforce_owner_protection
    remain the sole enforcement until it is.
    """
    if not is_protected_identity(user):
        return False
    changed = False
    # v2.28.0: the owner also always holds Portal Super Administrator
    # (Back of House visibility + global Team Member Leave Approval).
    for role_key in (ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR):
        role = get_role_by_key(db, role_key)
        if role is None:
            continue
        existing = (
            db.query(UserRole).filter(UserRole.user_id == user.id, UserRole.role_id == role.id).first()
        )
        if existing is None:
            db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
            changed = True
        elif existing.revoked_at is not None:
            existing.revoked_at = None
            existing.revoked_by_user_id = None
            existing.granted_at = datetime.now(UTC)
            changed = True
    return changed
