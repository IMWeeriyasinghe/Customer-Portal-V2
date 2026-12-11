"""
Portal Invitations service (architecture plan §8).

The recipient union reuses the same four sources as the View-As candidate
picker - provisioned users, BP-eligible ``employees.manager_email``, active
``client_managers``, and PENDING/APPROVED non-admin ``portal_preassignments``
- but WITHOUT the impersonation-containment filtering (an invitation never
impersonates). Each candidate is joined against ``entra_directory`` (by the
portal user's immutable Object ID where known, else validated email as a
tagged fallback) and against any existing ``portal_invitations`` row.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.client_manager import ClientManager
from app.models.employee import Employee
from app.models.invitation import (
    RESEND_GUARDED_STATUSES,
    STATUS_FIRST_LOGIN_COMPLETED,
    STATUS_REVOKED,
    PortalInvitation,
)
from app.models.preassignment import PortalPreassignment
from app.models.user import User
from app.services.entra_directory import build_directory_lookup, resolve_entra_match
from app.services.provisioning import normalize_email

_NON_ADMIN_INTENDED_ROLES = ("CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS")


@dataclass
class InvitationCandidate:
    email: str
    display_name: str | None
    has_logged_in: bool
    roles: list[str]
    target_user_id: str | None
    entra_object_id: str | None
    entra_tenant_id: str | None
    entra_match: str  # "oid" | "email" | "not_synced" | "none"
    entra_external_state: str | None  # PendingAcceptance | Accepted | ""
    invitation_state: str  # "" when no row yet
    welcome_state: str
    first_login_state: str  # "completed" | "pending"
    client_labels: list[str]


def _role_union(db: Session) -> dict[str, set[str]]:
    roles_by_email: dict[str, set[str]] = {}

    def add(email: str | None, role: str) -> None:
        n = normalize_email(email or "")
        if n:
            roles_by_email.setdefault(n, set()).add(role)

    for (email,) in (
        db.query(Employee.manager_email)
        .filter(Employee.manager_email.isnot(None), Employee.manager_email != "")
        .distinct()
        .all()
    ):
        add(email, "BUSINESS_PARTNER")

    for (email,) in (
        db.query(ClientManager.manager_email_normalized)
        .filter(ClientManager.is_active == true(), ClientManager.manager_email_normalized != "")
        .distinct()
        .all()
    ):
        add(email, "CLIENT_MANAGER")

    for email, role in (
        db.query(PortalPreassignment.email_normalized, PortalPreassignment.intended_role)
        .filter(
            PortalPreassignment.status.in_(("PENDING", "APPROVED")),
            PortalPreassignment.intended_role.in_(_NON_ADMIN_INTENDED_ROLES),
        )
        .distinct()
        .all()
    ):
        add(email, role)

    for u in db.query(User).filter(User.email_normalized != "").all():
        roles_by_email.setdefault(u.email_normalized, set())

    return roles_by_email


def list_candidates(
    db: Session,
    *,
    q: str = "",
    identity_type: str | None = None,
    invitation_state: str | None = None,
    first_login_state: str | None = None,
) -> list[InvitationCandidate]:
    roles_by_email = _role_union(db)
    emails = sorted(roles_by_email)

    users_by_email = {
        u.email_normalized: u
        for u in db.query(User).filter(User.email_normalized.in_(emails or [""])).all()
    }
    invitations_by_email = {
        inv.email_normalized: inv
        for inv in db.query(PortalInvitation)
        .filter(PortalInvitation.email_normalized.in_(emails or [""]))
        .all()
    }
    dir_by_oid, dir_by_mail = build_directory_lookup(db)

    out: list[InvitationCandidate] = []
    for email in emails:
        user = users_by_email.get(email)
        inv = invitations_by_email.get(email)

        match_result = resolve_entra_match(
            db,
            user=user,
            email_normalized=email,
            directory_by_oid=dir_by_oid,
            directory_by_mail=dir_by_mail,
        )
        directory = (
            dir_by_oid.get(match_result.entra_object_id)
            if match_result.status == "oid"
            else dir_by_mail.get(email)
            if match_result.status == "email"
            else None
        )

        has_logged_in = user is not None
        first_login_done = has_logged_in or (inv is not None and inv.first_login_at is not None)
        entra_oid = match_result.entra_object_id or None

        cand = InvitationCandidate(
            email=email,
            display_name=(
                (user.display_name if user else None)
                or (directory.display_name if directory else None)
                or (directory.upn if directory else None)
            ),
            has_logged_in=has_logged_in,
            roles=sorted(roles_by_email[email]),
            target_user_id=str(user.id) if user else None,
            entra_object_id=entra_oid,
            entra_tenant_id=directory.tenant_id if directory else None,
            entra_match=match_result.status,
            entra_external_state=match_result.external_state or None,
            invitation_state=inv.status if inv else "",
            welcome_state=inv.welcome_state if inv else "not_submitted",
            first_login_state="completed" if first_login_done else "pending",
            client_labels=[],
        )

        if q:
            hay = f"{cand.email} {cand.display_name or ''}".lower()
            if q.strip().lower() not in hay:
                continue
        if identity_type == "provisioned" and not has_logged_in:
            continue
        if identity_type == "prospective" and has_logged_in:
            continue
        if invitation_state and cand.invitation_state != invitation_state:
            continue
        if first_login_state and cand.first_login_state != first_login_state:
            continue
        out.append(cand)
    return out


def context_snapshot(db: Session, email_normalized: str) -> dict:
    """A small role/relationship snapshot captured at invitation-create time."""
    roles = _role_union(db).get(email_normalized, set())
    user = db.query(User).filter(User.email_normalized == email_normalized).first()
    return {
        "captured_at": datetime.now(UTC).isoformat(),
        "roles": sorted(roles),
        "has_user_row": user is not None,
        "is_active": bool(user.is_active) if user else None,
    }


def resend_is_in_cooldown(inv: PortalInvitation, settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    if inv.status not in RESEND_GUARDED_STATUSES or inv.sent_at is None:
        return False
    sent_at = inv.sent_at if inv.sent_at.tzinfo else inv.sent_at.replace(tzinfo=UTC)
    return datetime.now(UTC) - sent_at < timedelta(hours=settings.invitation_resend_cooldown_hours)


def record_first_login(db: Session, *, user: User) -> PortalInvitation | None:
    """
    Provisioning hook: promote a non-terminal invitation for this user's
    email to first_login_completed. Additive, best-effort; the caller
    commits. Returns the row it touched (for the audit event) or None.
    """
    email_n = normalize_email(user.email or "")
    if not email_n:
        return None
    inv = (
        db.query(PortalInvitation)
        .filter(PortalInvitation.email_normalized == email_n)
        .first()
    )
    if inv is None or inv.status in (STATUS_REVOKED, STATUS_FIRST_LOGIN_COMPLETED):
        return None
    inv.first_login_at = datetime.now(UTC)
    inv.target_user_id = user.id
    if user.entra_object_id and not inv.entra_object_id:
        inv.entra_object_id = user.entra_object_id
    inv.status = STATUS_FIRST_LOGIN_COMPLETED
    return inv


__all__ = [
    "InvitationCandidate",
    "context_snapshot",
    "list_candidates",
    "record_first_login",
    "resend_is_in_cooldown",
]


def local_first_name_for(db: Session, email: str) -> str | None:
    """A reliable first name for an invitation greeting, read only from data
    already held locally (no Graph / Entra / BambooHR call): the synced
    employee whose work email is exactly this address - when exactly one
    matches - contributes a single-part preferred name, else the legal first
    name. Anything else returns None and the greeting falls back to the
    email-derived name (the shared greeting resolver in the mail package)."""
    normalized = normalize_email(email or "")
    if not normalized:
        return None
    rows = db.execute(
        select(Employee.preferred_name, Employee.first_name)
        .where(func.lower(func.trim(Employee.work_email)) == normalized)
        .limit(2)
    ).all()
    if len(rows) != 1:
        return None
    preferred, first = rows[0]
    preferred = " ".join((preferred or "").split())
    if preferred and " " not in preferred:
        return preferred
    first = " ".join((first or "").split())
    return first or None
