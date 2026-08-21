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
import uuid

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import remove_empty_values
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    UserClientAssignment,
)
from app.models.client import Client
from app.models.preassignment import (
    STATUS_APPROVED,
    STATUS_CONVERTED,
    STATUS_PENDING,
    PortalPreassignment,
)
from app.models.user import User
from app.services.audit import record_audit_event

PORTAL_ADMIN_ROLE = "PORTAL_ADMIN"
_ACTIVATABLE_CLIENT_ROLES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS)

# Order matters: preferred_username (v2) is the primary, human-facing UPN
# claim; email is a v1/optional-claim fallback; upn is the v1-token
# equivalent of preferred_username; unique_name is the last-resort v1
# fallback. The first non-blank claim wins - never merged/concatenated.
EMAIL_CLAIM_KEYS = ("preferred_username", "email", "upn", "unique_name")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def resolve_entra_email(claims: dict) -> str:
    """
    Resolves a usable email from a validated token's claims, trying
    EMAIL_CLAIM_KEYS in order and returning the first non-blank (trimmed)
    value. Returns "" if none of them are usable - callers MUST treat that
    as a structured authentication failure, never provision a user with a
    blank email (see get_or_provision_user's own defensive guard below).
    """
    for key in EMAIL_CLAIM_KEYS:
        value = claims.get(key)
        if value is None:
            continue
        trimmed = str(value).strip()
        if trimmed:
            return trimmed
    return ""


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

    # client_id_hint is a plain, unconstrained String(64) (not an FK - see
    # docs/ROLE_RELATIONSHIP_ARCHITECTURE.md), so a malformed value is a
    # real possibility, not just a defensive formality. Real bug fixed
    # here: comparing a plain string against the Uuid-typed Client.id
    # column crashed unconditionally (SQLAlchemy's native Uuid type
    # requires an actual uuid.UUID for the bind parameter) - this path
    # had never been exercised by a test that actually resolved a real
    # client, so it went undetected until now.
    try:
        hint_id = uuid.UUID(preassignment.client_id_hint)
    except (ValueError, AttributeError):
        return

    client = db.query(Client).filter(Client.id == hint_id, Client.is_active == true()).first()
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
    """
    entra_object_id (oid) remains the sole stable identity: once a User
    row exists for an oid, that row is always returned, and email is
    never used to re-match an already-provisioned identity.

    email/display_name are trimmed and, for an EXISTING user, only ever
    used to backfill a currently-blank field (e.g. a user provisioned
    before this fix, or before a v1-token login supplied a usable claim
    for the first time) - an existing non-blank value is never replaced
    by an incoming one, blank or otherwise. A brand-new user is never
    created with a blank email - the caller (app/api/deps.py) must reject
    a token with no usable email claim before reaching here, and this
    function defends that invariant independently.
    """
    email = (email or "").strip()
    display_name = (display_name or "").strip()
    normalized = normalize_email(email)

    existing = db.query(User).filter(User.entra_object_id == entra_object_id).first()
    if existing:
        backfill = remove_empty_values(
            {"email": email, "email_normalized": normalized, "display_name": display_name}
        )
        changed = False
        for key, value in backfill.items():
            if not getattr(existing, key):
                setattr(existing, key, value)
                changed = True
        if changed:
            db.commit()
            db.refresh(existing)
        return existing

    if not email or not normalized:
        raise ValueError("Cannot provision a new user with a blank email")

    user = User(
        entra_object_id=entra_object_id,
        email=email,
        email_normalized=normalized,
        display_name=display_name,
        is_active=True,
    )
    db.add(user)
    db.flush()

    # email_normalized is not a hard-unique DB constraint (a second Entra
    # object id legitimately can carry the same email after e.g. an oid
    # rotation - entra_object_id, not email, is the trusted identity per
    # this module's own design, so a blocking constraint here would risk
    # turning a legitimate re-provisioning into a failed login). Detect
    # and audit the collision instead of silently ignoring it, so an
    # admin reviewing audit_events can investigate - never block sign-in.
    duplicate = (
        db.query(User)
        .filter(User.email_normalized == normalized, User.id != user.id, User.entra_object_id.isnot(None))
        .first()
    )
    if duplicate:
        record_audit_event(
            db,
            actor_user_id=user.id,
            action="identity.duplicate_email_detected",
            correlation_id=str(user.id),
            target_type="user",
            target_id=str(duplicate.id),
            details={"email_normalized": normalized},
        )

    # A preassignment moves PENDING -> APPROVED via admin review
    # (PATCH /admin/preassignments/{id}) before a person's first login -
    # activation must recognize both, or "Approve" silently becomes a
    # permanent access denial (a real bug found by investigation: the
    # admin-only status transition target, APPROVED, was never matched
    # here, so an approved preassignment could never actually activate).
    preassignment = (
        db.query(PortalPreassignment)
        .filter(
            PortalPreassignment.email_normalized == normalized,
            PortalPreassignment.status.in_((STATUS_PENDING, STATUS_APPROVED)),
        )
        .first()
    )
    if preassignment:
        _activate_preassignment(db, user, preassignment)

    db.commit()
    db.refresh(user)
    return user
