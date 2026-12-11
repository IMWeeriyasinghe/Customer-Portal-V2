"""
In-app Team Member Leave Approval notifications (v2.31.0).

Independent of the email path (``leave_approval_notifications.py``) and of
LEAVE_APPROVAL_NOTIFICATIONS_ENABLED: gated only by LEAVE_APPROVAL_UI_ENABLED
(the inbox links to the approval page).

* Created by the post-sync stage (``sync_leave_approval_inbox``) for every
  approver who may decide a newly discovered, eligible, genuinely pending
  request: Client User / Client Manager (incl. team scope) / derived Client
  Manager through their own relationships, and the Portal Super
  Administrator (global eligible Front of House scope). Never an ordinary
  Portal Administrator, Organisation-wide Viewer, Diji CS or read-only user -
  the same ``compute_approval_authority`` used for decisions decides.
* One item per (request, approver, request_version): repeated syncs add
  nothing; an amended request (new version) produces exactly one new item
  and resolves the old one (``request_changed``).
* Baseline: the first time the inbox runs in an environment every
  already-pending request is recorded as a READ baseline item - activation
  never floods approvers with "new" indicators. Marker in
  PortalRuntimeConfig ``leave_approval_inbox_baseline`` (``at`` +
  ``baseline_rows``). A request version that was already known when an
  approver first gains authority is recorded as read too (awaiting, not new).
* Lifecycle: unread -> read (``read_at``, per user, durable across devices;
  reading never touches the leave request) and awaiting -> resolved
  (``resolved_at`` / ``resolution``) once the request is decided by anyone -
  portal or natively in BambooHR - cancelled, or amended.
* Retrieval revalidates every item against the CURRENT authority: an item
  whose request the user can no longer decide (relationship ended, team
  changed, permission lost, employee no longer eligible) is never returned.
* Synthetic (``SYN-``) requests never produce an item.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.bamboo.time_off import STATUS_REQUESTED
from app.models.client import Client
from app.models.employee import Employee
from app.models.leave import LeaveRequest, LeaveType
from app.models.leave_approval import (
    RESOLVED_APPROVED,
    RESOLVED_CANCELLED,
    RESOLVED_REJECTED,
    RESOLVED_SUPERSEDED_VERSION,
    LeaveApprovalInboxItem,
)
from app.models.rbac import ROLE_PORTAL_SUPER_ADMINISTRATOR, Role, UserRole
from app.models.user import User
from app.services.leave_approval import (
    ApprovalAuthority,
    compute_approval_authority,
    current_client_ids,
    employee_display_name,
    employee_is_eligible,
    resolve_request_authority,
)
from app.services.leave_approval_provenance import is_synthetic
from app.services.notifications.leave_approval_notifications import (
    _AuthorityCache,
    _pending_requests,
    recipients_for,
)
from app.services.runtime_config import get_runtime_config, set_runtime_config

CONFIG_INBOX_BASELINE = "leave_approval_inbox_baseline"
LIST_LIMIT = 20
_SCAN_LIMIT = 200


def deep_link(leave_request_id: uuid.UUID) -> str:
    """Relative portal path (no tokens) - the same target as the email button."""
    return f"/leave?tab=approvals&request={leave_request_id}"


def resolution_for(request: LeaveRequest | None, version: str) -> str:
    """'' while the item is still actionable, otherwise why it is not."""
    if request is None:
        return RESOLVED_CANCELLED
    status = (request.status or "").lower()
    if status == STATUS_REQUESTED:
        return "" if (request.request_version or "") == version else RESOLVED_SUPERSEDED_VERSION
    if status == "approved":
        return RESOLVED_APPROVED
    if status in ("denied", "declined"):
        return RESOLVED_REJECTED
    return RESOLVED_CANCELLED


# --------------------------------------------------------------------------- #
# Creation / resolution (sync stage; never commits)                           #
# --------------------------------------------------------------------------- #
def super_administrators(db: Session) -> list[User]:
    """Active users with a Portal Super Administrator role row. Expiry and
    revocation are honoured by the authority check (``is_super``)."""
    return (
        db.query(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .filter(
            Role.key == ROLE_PORTAL_SUPER_ADMINISTRATOR, UserRole.revoked_at.is_(None), User.is_active == true()
        )
        .distinct()
        .all()
    )


def approvers_for(db: Session, request: LeaveRequest, cache: _AuthorityCache) -> list[User]:
    """Every active user who may decide this request (deduplicated)."""
    if is_synthetic(request.bamboo_request_id):
        return []
    employee = db.get(Employee, request.employee_id)
    if not employee_is_eligible(employee):
        return []
    out: dict[uuid.UUID, User] = {u.id: u for u in recipients_for(db, request, cache)}
    for user in super_administrators(db):
        if user.id not in out and cache.get(user).is_super:
            out[user.id] = user
    return list(out.values())


def resolve_inbox_items(db: Session, *, request_ids: set[uuid.UUID] | None = None) -> int:
    """Marks unresolved items whose request is no longer actionable."""
    q = (
        db.query(LeaveApprovalInboxItem, LeaveRequest)
        .outerjoin(LeaveRequest, LeaveRequest.id == LeaveApprovalInboxItem.leave_request_id)
        .filter(LeaveApprovalInboxItem.resolved_at.is_(None))
    )
    if request_ids is not None:
        if not request_ids:
            return 0
        q = q.filter(LeaveApprovalInboxItem.leave_request_id.in_(request_ids))
    count = 0
    now = datetime.now(UTC)
    for item, request in q.all():
        why = resolution_for(request, item.request_version)
        if why:
            item.resolved_at = now
            item.resolution = why
            count += 1
    return count


def _insert(db: Session, request: LeaveRequest, user: User, *, read: bool, baseline: bool) -> bool:
    try:
        with db.begin_nested():
            db.add(
                LeaveApprovalInboxItem(
                    leave_request_id=request.id,
                    recipient_user_id=user.id,
                    request_version=request.request_version or "",
                    baseline=baseline,
                    read_at=datetime.now(UTC) if read else None,
                    resolution="",
                )
            )
    except IntegrityError:
        return False
    return True


@dataclass
class InboxSyncResult:
    status: str = "disabled"
    created: int = 0
    baseline: int = 0
    resolved: int = 0

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def sync_leave_approval_inbox(db: Session, settings: Settings) -> InboxSyncResult:
    """Post-sync step. Resolution always runs (harmless); creation only while
    the approval page exists. Never commits."""
    result = InboxSyncResult()
    result.resolved = resolve_inbox_items(db)
    if not settings.leave_approval_ui_enabled:
        return result
    cfg = get_runtime_config(db, CONFIG_INBOX_BASELINE, settings.environment) or {}
    baseline_done = bool(cfg.get("established"))
    cache = _AuthorityCache(db, settings)
    for request in _pending_requests(db):
        version = request.request_version or ""
        existing = {
            r[0]
            for r in db.query(LeaveApprovalInboxItem.recipient_user_id).filter(
                LeaveApprovalInboxItem.leave_request_id == request.id,
                LeaveApprovalInboxItem.request_version == version,
            )
        }
        known_version = bool(existing)
        for user in approvers_for(db, request, cache):
            if user.id in existing:
                continue
            if not baseline_done:
                if _insert(db, request, user, read=True, baseline=True):
                    result.baseline += 1
            elif _insert(db, request, user, read=known_version, baseline=False):
                result.created += 1
    if not baseline_done:
        set_runtime_config(
            db,
            CONFIG_INBOX_BASELINE,
            settings.environment,
            {"established": True, "at": datetime.now(UTC).isoformat(), "baseline_rows": result.baseline},
        )
        result.status = "baseline_established"
    else:
        result.status = "ok"
    return result


# --------------------------------------------------------------------------- #
# Retrieval (revalidated every time)                                          #
# --------------------------------------------------------------------------- #
@dataclass
class InboxEntry:
    id: uuid.UUID
    request_id: uuid.UUID
    team_member: str
    client_name: str | None
    leave_type: str | None
    start_date: object
    end_date: object
    amount: float
    units: str
    created_at: datetime
    status: str
    state: str  # "awaiting" | "resolved"
    resolution: str
    is_read: bool
    is_new: bool
    link: str


def _display_status(request: LeaveRequest, resolution: str) -> str:
    if not resolution:
        return "pending_approval"
    return resolution


def _visible(
    db: Session, authority: ApprovalAuthority, item: LeaveApprovalInboxItem, request: LeaveRequest | None
) -> tuple[Employee, uuid.UUID | None] | None:
    if request is None or is_synthetic(request.bamboo_request_id):
        return None
    resolved = resolve_request_authority(db, authority, request)
    if resolved is None:
        return None
    return resolved[0], resolved[1]


def list_inbox(
    db: Session, settings: Settings, user: User, *, limit: int = LIST_LIMIT
) -> tuple[list[InboxEntry], int]:
    """(newest visible items, unread actionable count) for ``user``."""
    authority = compute_approval_authority(db, user, settings)
    if not authority.has_any:
        return [], 0
    rows = (
        db.query(LeaveApprovalInboxItem, LeaveRequest)
        .outerjoin(LeaveRequest, LeaveRequest.id == LeaveApprovalInboxItem.leave_request_id)
        .filter(LeaveApprovalInboxItem.recipient_user_id == user.id)
        .order_by(LeaveApprovalInboxItem.created_at.desc(), LeaveApprovalInboxItem.id)
        .limit(_SCAN_LIMIT)
        .all()
    )
    entries: list[InboxEntry] = []
    unread = 0
    type_names: dict[uuid.UUID, str] = {}
    client_names: dict[uuid.UUID, str] = {}
    for item, request in rows:
        visible = _visible(db, authority, item, request)
        if visible is None:
            continue
        employee, client_id = visible
        resolution = item.resolution or resolution_for(request, item.request_version)
        awaiting = not resolution
        is_new = awaiting and item.read_at is None
        unread += int(is_new)
        if len(entries) >= limit:
            continue
        if client_id is None:
            current = current_client_ids(db, employee.id)
            client_id = (
                request.client_id if request.client_id in current else next(iter(sorted(current, key=str)), None)
            )
        if client_id is not None and client_id not in client_names:
            c = db.get(Client, client_id)
            client_names[client_id] = c.name if c else ""
        if request.leave_type_id not in type_names:
            lt = db.get(LeaveType, request.leave_type_id)
            type_names[request.leave_type_id] = lt.name if lt else ""
        entries.append(
            InboxEntry(
                id=item.id,
                request_id=request.id,
                team_member=employee_display_name(employee),
                client_name=client_names.get(client_id) if client_id else None,
                leave_type=type_names.get(request.leave_type_id) or None,
                start_date=request.start_date,
                end_date=request.end_date,
                amount=float(request.amount or 0),
                units=request.units or "hours",
                created_at=item.created_at,
                status=_display_status(request, resolution),
                state="awaiting" if awaiting else "resolved",
                resolution=resolution,
                is_read=item.read_at is not None,
                is_new=is_new,
                link=deep_link(request.id),
            )
        )
    return entries, unread


def mark_read(
    db: Session,
    user: User,
    *,
    item_ids: list[uuid.UUID] | None = None,
    request_id: uuid.UUID | None = None,
    all_items: bool = False,
) -> int:
    """Marks the caller's OWN items read. Never touches the leave request.
    Returns how many items changed. Commits."""
    q = db.query(LeaveApprovalInboxItem).filter(
        LeaveApprovalInboxItem.recipient_user_id == user.id, LeaveApprovalInboxItem.read_at.is_(None)
    )
    if not all_items:
        if item_ids:
            q = q.filter(LeaveApprovalInboxItem.id.in_(item_ids))
        elif request_id is not None:
            q = q.filter(LeaveApprovalInboxItem.leave_request_id == request_id)
        else:
            return 0
    now = datetime.now(UTC)
    changed = 0
    for item in q.all():
        item.read_at = now
        changed += 1
    db.commit()
    return changed


__all__ = [
    "CONFIG_INBOX_BASELINE",
    "InboxEntry",
    "approvers_for",
    "deep_link",
    "list_inbox",
    "mark_read",
    "resolution_for",
    "resolve_inbox_items",
    "sync_leave_approval_inbox",
]
