"""
User provisioning / preassignment activation policy (FLOW.md §8 P0-2,
Gate 2).

Entra proves identity; this module decides what portal identity that maps
to. Rules:

- entra_object_id is the trusted identity after first login (FLOW.md §5) —
  once a User row exists for an object id, that row is always returned;
  email is never used to re-match an already-provisioned identity.
- On first login with no existing User row, email may help PRE-match an
  approved PortalPreassignment (normalized, case-insensitive) — but this
  never expands access beyond what the preassignment explicitly approved,
  and a client_id_hint that doesn't resolve to a real, active client is
  never silently ignored in a way that grants broader access.
- No matching preassignment => a bare authenticated User row with zero
  relationships is created. This is not an error: FLOW.md §13 case 2
  requires "authenticated user with no active relationship" to be a normal,
  fail-closed state, not a login failure.
"""
from sqlalchemy.orm import Session

from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    UserClientAssignment,
)
from app.models.client import Client
from app.models.preassignment import (
    STATUS_CONVERTED,
    STATUS_PENDING,
    PortalPreassignment,
)
from app.models.user import User

PORTAL_ADMIN_ROLE = "PORTAL_ADMIN"
_ACTIVATABLE_CLIENT_ROLES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _activate_preassignment(db: Session, user: User, preassignment: PortalPreassignment) -> None:
    preassignment.status = STATUS_CONVERTED

    if preassignment.intended_role == PORTAL_ADMIN_ROLE:
        # Global role, not a client relationship - explicitly admin-
        # approved in advance (someone with an existing Portal Admin
        # session created this preassignment via the admin API), so
        # activating it on first login does not violate "never
        # auto-promote" - the promotion decision was already made by an
        # existing admin, not inferred from the login itself.
        user.is_portal_admin = True
        return

    if preassignment.intended_role not in _ACTIVATABLE_CLIENT_ROLES:
        # DIJI_BP (and anything else) needs an employee_id the preassignment
        # record does not carry — activation is left to an explicit admin
        # action (FLOW.md §8 P0 admin capability "manage/consume approved
        # preassignments"), not guessed here.
        return

    if not preassignment.client_id_hint:
        return

    client = db.query(Client).filter(Client.id == preassignment.client_id_hint, Client.is_active.is_(True)).first()
    if not client:
        # An unresolvable/inactive client hint must never silently grant a
        # broader relationship than what was approved — leave unconverted
        # in effect (status is still marked CONVERTED above since the
        # preassignment intent was consumed, but no relationship is created;
        # an admin can grant the relationship manually via Gate 5 tooling).
        return

    manager_scope = CLIENT_WIDE if preassignment.intended_role == CLIENT_MANAGER else None
    db.add(
        UserClientAssignment(
            user_id=user.id,
            client_id=client.id,
            assignment_type=preassignment.intended_role,
            manager_scope=manager_scope,
        )
    )


def get_or_provision_user(db: Session, *, entra_object_id: str, email: str, display_name: str) -> User:
    existing = db.query(User).filter(User.entra_object_id == entra_object_id).first()
    if existing:
        return existing

    normalized = normalize_email(email)
    user = User(
        entra_object_id=entra_object_id,
        email=email,
        email_normalized=normalized,
        display_name=display_name,
        is_active=True,
    )
    db.add(user)
    db.flush()

    preassignment = (
        db.query(PortalPreassignment)
        .filter(
            PortalPreassignment.email_normalized == normalized,
            PortalPreassignment.status == STATUS_PENDING,
        )
        .first()
    )
    if preassignment:
        _activate_preassignment(db, user, preassignment)

    db.commit()
    db.refresh(user)
    return user
