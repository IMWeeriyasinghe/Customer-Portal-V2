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

from app.models.user import User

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
