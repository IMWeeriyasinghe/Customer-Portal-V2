"""
Team Member Leave Approval - approval origin and approver provenance (v2.29.0).

Origin answers "where was this decision MADE", independently of where the
portal learnt the status (every status arrives through the BambooHR sync):

* ``customer_portal`` - ONLY from a ledger row (``LeaveApprovalDecision``)
  with ``actor_attribution == "portal"`` whose decision matches the current
  status. Its approver is the row's immutable snapshot (name, email, user id,
  authority, client context) captured before the BambooHR call. A later sync
  never overwrites it: the sync does not record an external observation for
  a status that a verified portal row explains.
* ``bamboohr`` - ONLY with positive evidence: the BambooHR user directory
  (``GET /meta/users``, read-only, cached; ``BAMBOO_USER_DIRECTORY_ENABLED``)
  resolves ``status.lastChangedByUserId`` to a real user, that id is NOT the
  portal's own integration user (``BAMBOO_INTEGRATION_USER_ID``, which must
  be configured), and no portal row explains the status. BambooHR documents
  that id only as the user who LAST changed the status, so the person is
  presented as "last status change in BambooHR by", never as a proven
  approver, and only to internal/admin viewers.
* ``unverified`` - everything else (historical requests, directory off,
  unknown id, portal attempt whose effect could not be attributed). The
  approver is "Approver information unavailable". Nothing is inferred.

Pending and cancelled requests carry no origin and no approver.
See docs/integrations/bamboohr/TIME_OFF_APPROVAL_PROVENANCE.md.
"""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.bamboo.time_off import as_utc
from app.models.leave import LeaveRequest
from app.models.leave_approval import (
    ATTRIBUTION_PORTAL,
    ORIGIN_BAMBOOHR,
    ORIGIN_CUSTOMER_PORTAL,
    ORIGIN_UNVERIFIED,
    STATE_CONFIRMED,
    SYNTHETIC_PREFIX,
    LeaveApprovalDecision,
    LeaveExternalDecision,
)
from app.services.audit import record_audit_event

logger = logging.getLogger(__name__)

APPROVED = ("approved",)
REJECTED = ("denied", "declined")
FINAL_DECIDED = (*APPROVED, *REJECTED)
_DECISION_FOR_STATUS = {"approved": "approve", "denied": "reject", "declined": "reject"}

# A verified portal decision explains the current status unless BambooHR's
# `updated` moved on well after it (a later change made elsewhere).
PORTAL_EXPLAINS_WINDOW = timedelta(minutes=10)

ORIGIN_LABELS = {
    ORIGIN_CUSTOMER_PORTAL: "Customer Portal",
    ORIGIN_BAMBOOHR: "BambooHR",
    ORIGIN_UNVERIFIED: "Approval source unverified",
}
APPROVER_UNAVAILABLE = "Approver information unavailable"
SYNTHETIC_LABEL = "Synthetic test - BambooHR not changed"


def is_synthetic(bamboo_request_id: str | None) -> bool:
    return str(bamboo_request_id or "").startswith(SYNTHETIC_PREFIX)


# --------------------------------------------------------------------------- #
# Viewer                                                                      #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Viewer:
    """What the caller may see of an approver. ``internal`` = Portal
    Administrator / Super Administrator: name, email and authority of every
    approver. A customer sees only the NAME of a portal approver who acted
    under one of the customer's own clients (or as a Diji Super
    Administrator); never a BambooHR user's identity, never any email."""

    internal: bool
    client_ids: frozenset[uuid.UUID] = frozenset()


# --------------------------------------------------------------------------- #
# Read model                                                                  #
# --------------------------------------------------------------------------- #
@dataclass
class Provenance:
    origin: str | None = None
    origin_label: str = ""
    decision: str | None = None
    approver_name: str | None = None
    approver_email: str | None = None
    approver_role: str | None = None
    approver_note: str = ""
    decided_at: datetime | None = None
    confirmation: str = ""  # "confirmed" | "pending" | "unavailable" | ""
    synthetic: bool = False
    synthetic_label: str = ""

    def as_dict(self) -> dict:
        return {
            "origin": self.origin,
            "origin_label": self.origin_label,
            "decision": self.decision,
            "approver_name": self.approver_name,
            "approver_email": self.approver_email,
            "approver_role": self.approver_role,
            "approver_note": self.approver_note,
            "decided_at": self.decided_at,
            "confirmation": self.confirmation,
            "synthetic": self.synthetic,
            "synthetic_label": self.synthetic_label,
        }


def _portal_explains(row: LeaveApprovalDecision, request: LeaveRequest) -> bool:
    status = (request.status or "").lower()
    if row.state != STATE_CONFIRMED or row.actor_attribution != ATTRIBUTION_PORTAL:
        return False
    if _DECISION_FOR_STATUS.get(status) != row.decision:
        return False
    updated = as_utc(request.bamboo_updated_at)
    done = as_utc(row.completed_at) or as_utc(row.decided_at)
    return updated is None or done is None or updated <= done + PORTAL_EXPLAINS_WINDOW


def _portal_provenance(row: LeaveApprovalDecision, viewer: Viewer) -> Provenance:
    may_name = viewer.internal or row.client_id is None or row.client_id in viewer.client_ids
    synthetic = is_synthetic(row.bamboo_request_id)
    return Provenance(
        origin=ORIGIN_CUSTOMER_PORTAL,
        origin_label=ORIGIN_LABELS[ORIGIN_CUSTOMER_PORTAL],
        decision=row.decision,
        approver_name=(row.actor_name or None) if may_name else None,
        approver_email=(row.actor_email or None) if viewer.internal else None,
        approver_role=row.actor_authority if viewer.internal else None,
        approver_note=row.note or "" if may_name else "",
        decided_at=row.decided_at,
        confirmation="confirmed",
        synthetic=synthetic,
        synthetic_label=SYNTHETIC_LABEL if synthetic else "",
    )


def _external_provenance(ext: LeaveExternalDecision, viewer: Viewer) -> Provenance:
    bamboo = ext.origin == ORIGIN_BAMBOOHR
    show = bamboo and viewer.internal
    synthetic = is_synthetic(ext.bamboo_request_id)
    return Provenance(
        origin=ext.origin,
        origin_label=ORIGIN_LABELS.get(ext.origin, ORIGIN_LABELS[ORIGIN_UNVERIFIED]),
        decision=_DECISION_FOR_STATUS.get(ext.status),
        approver_name=(ext.approver_name or None) if show else None,
        approver_email=(ext.approver_email or None) if show else None,
        approver_role="bamboohr_user" if show else None,
        decided_at=ext.bamboo_updated_at or ext.observed_at,
        confirmation="confirmed",
        synthetic=synthetic,
        synthetic_label=SYNTHETIC_LABEL if synthetic else "",
    )


def _unverified(request: LeaveRequest) -> Provenance:
    synthetic = is_synthetic(request.bamboo_request_id)
    return Provenance(
        origin=ORIGIN_UNVERIFIED,
        origin_label=ORIGIN_LABELS[ORIGIN_UNVERIFIED],
        decision=_DECISION_FOR_STATUS.get((request.status or "").lower()),
        decided_at=request.bamboo_updated_at,
        confirmation="unavailable",
        synthetic=synthetic,
        synthetic_label=SYNTHETIC_LABEL if synthetic else "",
    )


def provenance_for_requests(
    db: Session, requests: Iterable[LeaveRequest], viewer: Viewer
) -> dict[uuid.UUID, Provenance]:
    """Batched: two queries for any number of requests. Only approved /
    rejected requests get an entry (pending/cancelled: no origin)."""
    decided = [r for r in requests if (r.status or "").lower() in FINAL_DECIDED]
    if not decided:
        return {}
    ids = [r.id for r in decided]
    portal: dict[uuid.UUID, LeaveApprovalDecision] = {}
    for row in (
        db.query(LeaveApprovalDecision)
        .filter(LeaveApprovalDecision.leave_request_id.in_(ids), LeaveApprovalDecision.state == STATE_CONFIRMED)
        .order_by(LeaveApprovalDecision.decided_at)
    ):
        portal[row.leave_request_id] = row
    external: dict[uuid.UUID, LeaveExternalDecision] = {}
    for ext in (
        db.query(LeaveExternalDecision)
        .filter(LeaveExternalDecision.leave_request_id.in_(ids))
        .order_by(LeaveExternalDecision.observed_at)
    ):
        external[ext.leave_request_id] = ext

    out: dict[uuid.UUID, Provenance] = {}
    for request in decided:
        status = (request.status or "").lower()
        row = portal.get(request.id)
        ext = external.get(request.id)
        ext_current = ext if ext is not None and ext.status == status else None
        if row is not None and _portal_explains(row, request) and (
            ext_current is None or (as_utc(ext_current.observed_at) or datetime.min.replace(tzinfo=UTC))
            <= (as_utc(row.completed_at) or as_utc(row.decided_at))
        ):
            out[request.id] = _portal_provenance(row, viewer)
        elif ext_current is not None:
            out[request.id] = _external_provenance(ext_current, viewer)
        else:
            out[request.id] = _unverified(request)
    return out


def history_for_request(db: Session, request: LeaveRequest, viewer: Viewer) -> list[dict]:
    """Chronological history. Each event says whether its information is
    actual (recorded) or unavailable; nothing is reconstructed."""
    events: list[dict] = []
    if request.bamboo_created_at:
        events.append({"at": request.bamboo_created_at, "kind": "submitted",
                       "label": "Submitted in BambooHR", "available": True})
    rows = (
        db.query(LeaveApprovalDecision)
        .filter(LeaveApprovalDecision.leave_request_id == request.id)
        .order_by(LeaveApprovalDecision.decided_at)
        .all()
    )
    for row in rows:
        p = _portal_provenance(row, viewer)
        verb = "Approval" if row.decision == "approve" else "Rejection"
        events.append({
            "at": row.decided_at, "kind": "portal_decision", "label": f"{verb} submitted in the Customer Portal",
            "available": True, "actor_name": p.approver_name, "actor_email": p.approver_email,
            "actor_role": p.approver_role, "note": p.approver_note, "state": row.state,
            "synthetic": p.synthetic,
        })
        if row.state == STATE_CONFIRMED:
            events.append({
                "at": row.completed_at or row.decided_at, "kind": "bamboohr_confirmed",
                "label": SYNTHETIC_LABEL if p.synthetic else (
                    "BambooHR confirmed the decision" if row.actor_attribution == ATTRIBUTION_PORTAL
                    else "BambooHR shows this status - portal attribution unconfirmed"),
                "available": True, "synthetic": p.synthetic,
            })
    for ext in (
        db.query(LeaveExternalDecision)
        .filter(LeaveExternalDecision.leave_request_id == request.id)
        .order_by(LeaveExternalDecision.observed_at)
    ):
        p = _external_provenance(ext, viewer)
        verb = "Approved" if ext.status in APPROVED else "Rejected"
        events.append({
            "at": ext.bamboo_updated_at or ext.observed_at, "kind": "synced_decision",
            "label": f"{verb} - seen by BambooHR sync ({p.origin_label})", "available": True,
            "actor_name": p.approver_name, "actor_email": p.approver_email, "actor_role": p.approver_role,
            "actor_unavailable_reason": None if p.approver_name else APPROVER_UNAVAILABLE,
        })
    status = (request.status or "").lower()
    if status in FINAL_DECIDED and not any(e["kind"] in ("synced_decision", "bamboohr_confirmed") for e in events):
        events.append({"at": request.bamboo_updated_at, "kind": "synced_decision",
                       "label": "Decision seen by BambooHR sync - approver information unavailable",
                       "available": False, "actor_unavailable_reason": APPROVER_UNAVAILABLE})
    if request.bamboo_updated_at:
        events.append({"at": request.bamboo_updated_at, "kind": "synced",
                       "label": "Last updated in BambooHR", "available": True})
    epoch = datetime.min.replace(tzinfo=UTC)
    events.sort(key=lambda e: as_utc(e["at"]) or epoch)
    return events


# --------------------------------------------------------------------------- #
# BambooHR user directory (read-only, cached)                                 #
# --------------------------------------------------------------------------- #
@dataclass
class _DirectoryCache:
    users: dict[str, dict] = field(default_factory=dict)
    fetched_at: float = 0.0


_CACHE = _DirectoryCache()


def load_user_directory(settings: Settings, client) -> dict[str, dict] | None:
    """BambooHR /meta/users, cached in-process for the configured TTL (one GET
    per TTL at most, never per request). None when disabled or unavailable."""
    if not settings.bamboo_user_directory_enabled or client is None or not hasattr(client, "list_users"):
        return None
    ttl = max(5, int(settings.bamboo_user_directory_ttl_minutes or 0)) * 60
    if _CACHE.users and time.monotonic() - _CACHE.fetched_at < ttl:
        return _CACHE.users
    try:
        users = client.list_users()
    except Exception:  # noqa: BLE001 - an unavailable directory means "unverified", never a sync failure
        logger.warning("BambooHR user directory unavailable; decisions stay unverified")
        return _CACHE.users or None
    _CACHE.users = users or {}
    _CACHE.fetched_at = time.monotonic()
    return _CACHE.users


def reset_user_directory_cache() -> None:
    _CACHE.users = {}
    _CACHE.fetched_at = 0.0


def classify_external(
    last_changed_by: str | None, settings: Settings, directory: dict[str, dict] | None
) -> tuple[str, str, str]:
    """(origin, approver_name, approver_email) for a status the portal did not
    verifiably cause. "bamboohr" only with ALL the positive evidence listed in
    the module docstring; otherwise ("unverified", "", "")."""
    uid = str(last_changed_by or "").strip()
    integration = str(settings.bamboo_integration_user_id or "").strip()
    if not uid or not integration or uid == integration or not directory:
        return ORIGIN_UNVERIFIED, "", ""
    user = directory.get(uid)
    if not isinstance(user, dict) or str(user.get("id", uid)) != uid:
        return ORIGIN_UNVERIFIED, "", ""
    name = " ".join(p for p in (str(user.get("firstName") or "").strip(),
                                str(user.get("lastName") or "").strip()) if p)
    if not name:
        return ORIGIN_UNVERIFIED, "", ""
    return ORIGIN_BAMBOOHR, name[:255], str(user.get("email") or "")[:320]


# --------------------------------------------------------------------------- #
# Sync: externally observed decisions (idempotent)                            #
# --------------------------------------------------------------------------- #
def dedupe_key(request: LeaveRequest) -> str:
    updated = as_utc(request.bamboo_updated_at)
    stamp = updated.strftime("%Y-%m-%dT%H:%M:%SZ") if updated else "-"
    return f"{request.bamboo_request_id}:{(request.status or '').lower()}:{stamp}"[:160]


def _audit_external(db: Session, ext: LeaveExternalDecision, actor_user_id: uuid.UUID) -> None:
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action="leave_approval.external_decision_observed",
        correlation_id=f"leave-ext-{ext.id}",
        target_type="leave_request",
        target_id=str(ext.leave_request_id),
        details={
            "observed_by": "bamboohr_sync",
            "origin": ext.origin,
            "status": ext.status,
            "outcome": _DECISION_FOR_STATUS.get(ext.status),
            "bamboo_request_id": ext.bamboo_request_id,
            "employee_id": str(ext.employee_id),
            "bamboo_updated_at": ext.bamboo_updated_at.isoformat() if ext.bamboo_updated_at else None,
            "integration_actor": ext.integration_actor or None,
            "approver_name": ext.approver_name or None,
            "approver_email": ext.approver_email or None,
            "dedupe_key": ext.dedupe_key,
        },
        commit=False,
    )
    ext.audited_at = datetime.now(UTC)


def observe_external_decisions(
    db: Session,
    settings: Settings,
    *,
    actor_user_id: uuid.UUID | None,
    directory: dict[str, dict] | None = None,
) -> dict[str, int]:
    """After a sync: record every approved/rejected status no verified portal
    row explains, once per (request, status, BambooHR updated). Repeated
    syncs add nothing; a later re-decision (new `updated`) adds a new row and
    a new audit event; earlier rows/events are never touched. Audit events
    need a real actor (AuditEvent.actor_user_id is mandatory) - without one
    the row is recorded now and audited by the next sync that has one.
    Synthetic (SYN-) requests are never observed. Flushes only."""
    counts = {"observed": 0, "bamboohr": 0, "unverified": 0, "audited": 0}
    candidates = (
        db.query(LeaveRequest)
        .filter(LeaveRequest.status.in_(FINAL_DECIDED))
        .filter(~LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX))
        .all()
    )
    if candidates:
        keys = {dedupe_key(r): r for r in candidates}
        seen = {
            k for (k,) in db.query(LeaveExternalDecision.dedupe_key).filter(
                LeaveExternalDecision.dedupe_key.in_(list(keys))
            )
        }
        latest: dict[uuid.UUID, LeaveApprovalDecision] = {}
        for row in (
            db.query(LeaveApprovalDecision)
            .filter(LeaveApprovalDecision.leave_request_id.in_([r.id for r in candidates]))
            .filter(LeaveApprovalDecision.state == STATE_CONFIRMED)
            .order_by(LeaveApprovalDecision.decided_at)
        ):
            latest[row.leave_request_id] = row
        now = datetime.now(UTC)
        for key, request in keys.items():
            if key in seen:
                continue
            row = latest.get(request.id)
            if row is not None and _portal_explains(row, request):
                # Verified portal origin: never overwritten by the sync.
                continue
            origin, name, email = classify_external(request.bamboo_last_changed_by, settings, directory)
            ext = LeaveExternalDecision(
                leave_request_id=request.id,
                bamboo_request_id=request.bamboo_request_id,
                employee_id=request.employee_id,
                status=(request.status or "").lower(),
                bamboo_updated_at=request.bamboo_updated_at,
                dedupe_key=key,
                origin=origin,
                integration_actor=request.bamboo_last_changed_by or "",
                approver_name=name,
                approver_email=email,
                observed_at=now,
            )
            try:
                with db.begin_nested():
                    db.add(ext)
                    db.flush()
            except IntegrityError:
                continue
            counts["observed"] += 1
            counts[origin] = counts.get(origin, 0) + 1
    if actor_user_id is not None:
        for ext in db.query(LeaveExternalDecision).filter(LeaveExternalDecision.audited_at.is_(None)).all():
            _audit_external(db, ext, actor_user_id)
            counts["audited"] += 1
        db.flush()
    return counts


__all__ = [
    "APPROVER_UNAVAILABLE",
    "ORIGIN_LABELS",
    "SYNTHETIC_LABEL",
    "Provenance",
    "Viewer",
    "classify_external",
    "dedupe_key",
    "history_for_request",
    "is_synthetic",
    "load_user_directory",
    "observe_external_decisions",
    "provenance_for_requests",
    "reset_user_directory_cache",
]


def observe_synced_decisions(
    db: Session, settings: Settings, *, actor_user_id: uuid.UUID | None
) -> dict[str, int]:
    """Sync entry point: loads the (cached, read-only) BambooHR user directory
    only when BAMBOO_USER_DIRECTORY_ENABLED, then records observations."""
    directory = None
    if settings.bamboo_user_directory_enabled and settings.bamboo_company_domain and settings.bamboo_api_key:
        from app.integrations.bamboo.client import BambooHRClient

        with BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key) as c:
            directory = load_user_directory(settings, c)
    return observe_external_decisions(db, settings, actor_user_id=actor_user_id, directory=directory)
