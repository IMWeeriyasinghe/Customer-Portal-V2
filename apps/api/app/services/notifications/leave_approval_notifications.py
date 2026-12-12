"""
Team Member Leave Approval email notifications (v2.28.0, CP-03).

Independent of approval authority and of BambooHR write-back: everything here
is gated by LEAVE_APPROVAL_NOTIFICATIONS_ENABLED, which stops BOTH queueing and
the delivery of rows already queued.

Effective flag combinations (see ``emails_effective``):

======== ============= ========== =============================================
UI flag  Notifications Write-back Behaviour
======== ============= ========== =============================================
off      any           any        No page, no emails (an email would link to a
                                  page that returns 404). Queued rows are held,
                                  never sent, and revalidated if later enabled.
on       off           any        Approvers use the page; no emails.
on       on            off        v2.31.0: NO emails (an approval could not
                                  be made, so the email would not be
                                  actionable); page still visible.
on       on            on         Full feature. In DEV/UAT write-back is
                                  limited to allowlisted request ids, so a
                                  request outside the allowlist is recorded
                                  as suppressed ("approval_not_possible").
======== ============= ========== =============================================

v2.31.0 email statuses (stored -> presented, ``EMAIL_STATUS_LABELS``):
pending -> queued (attempts > 0 = retry queued), sending -> claimed by the
processor, sent -> ACCEPTED by the mail transport (not proof of delivery),
failed -> failed after MAX_ATTEMPTS or outcome unknown, skipped ->
suppressed (reason in last_error), baseline -> recorded at activation, never
emailed. A row left in ``sending`` by a crash is never re-sent automatically
(it may have been accepted): after STALE_SENDING_AFTER it becomes failed
with ``send_outcome_unknown``. Reading the baseline count: PortalRuntimeConfig
key ``leave_approval_notification_baseline`` (``at``, ``baseline_rows``), or
``SELECT COUNT(*) FROM leave_approval_notifications WHERE status='baseline'``.

Turning notifications off never affects the page or write-back.

* Recipients: portal users whose own customer relationship authorises them
  to decide the request (app/services/leave_approval.py) - never every user
  of the client, never the Portal Super Administrator (who sees everything
  in the app but is not emailed per request).
* One row per (request, recipient, request_version) - the UNIQUE constraint
  makes repeated syncs idempotent; a modified request (new version) gets one
  fresh email.
* Baseline: the first time notifications run in an environment, every
  already-pending request is recorded as ``baseline`` (never emailed), so
  enabling the feature cannot flood customers with historical requests. The
  marker lives in PortalRuntimeConfig (``leave_approval_notification_baseline``).
* Delivery revalidates the request (still requested, same version, eligible)
  and the recipient (active, still authorised) immediately before sending.
  The transport's allowlist guard is NOT bypassed (DEV/UAT stay allowlisted).
* Unroutable requests (no authorised customer recipient) -> an operational
  audit event per request/version and at most ONE internal digest per sync
  run to the existing runtime-config notification recipients.
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.bamboo.time_off import STATUS_REQUESTED
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, STATUS_ACTIVE, UserClientAssignment
from app.models.client import Client
from app.models.derived_access import GRANT_ACTIVE, KIND_CLIENT_MANAGER, DerivedAccessGrant
from app.models.employee import Employee
from app.models.leave import LeaveRequest, LeaveType
from app.models.leave_approval import (
    NOTIFY_BASELINE,
    NOTIFY_FAILED,
    NOTIFY_PENDING,
    NOTIFY_SENDING,
    NOTIFY_SENT,
    NOTIFY_SKIPPED,
    SYNTHETIC_PREFIX,
    LeaveApprovalNotification,
)
from app.models.user import User
from app.services.audit import record_audit_event
from app.services.leave_approval import (
    ApprovalAuthority,
    compute_approval_authority,
    current_client_ids,
    employee_display_name,
    employee_is_eligible,
    writeback_refusal,
)
from app.services.leave_approval_provenance import is_synthetic
from app.services.mail.greeting import resolve_invitation_greeting
from app.services.mail.transport import (
    LOGO_CID,
    InlineImage,
    MailMessage,
    _env_marker,
    build_transport,
    load_logo_bytes,
)
from app.services.runtime_config import get_notification_recipients, get_runtime_config, set_runtime_config

logger = logging.getLogger(__name__)

SUBJECT = "Customer Portal | New Leave Request Awaiting Approval"
CONFIG_BASELINE = "leave_approval_notification_baseline"
CONFIG_UNROUTABLE_REPORTED = "leave_approval_unroutable_reported"
MAX_ATTEMPTS = 5
BATCH_LIMIT = 50
_STATUS_SENDING = NOTIFY_SENDING
STALE_SENDING_AFTER = timedelta(minutes=15)
SUPPRESSED_APPROVAL_NOT_POSSIBLE = "approval_not_possible"
# v2.31.2: the remembered keys live in portal_runtime_config.value
# (Unicode(4000)). Full "<uuid>:<64-hex version>" keys overflowed it on Azure
# SQL (~105 chars each; 70 pending requests = ~7,350 chars) and the whole
# leave-approval sync step failed. Keys are now 16-hex digests and the stored
# JSON is trimmed (oldest first) to stay under the column limit.
_UNROUTABLE_MEMORY = 200
_RUNTIME_VALUE_MAX = 3900


@dataclass
class QueueResult:
    status: str = "disabled"
    queued: int = 0
    baseline: int = 0
    obsoleted: int = 0
    suppressed: int = 0
    unroutable: int = 0
    digest_sent: bool = False

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class DeliveryResult:
    processed: int = 0
    sent: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def portal_link(settings: Settings, leave_request_id: uuid.UUID) -> str:
    base = (settings.portal_public_url or settings.portal_base_url or "").rstrip("/")
    return f"{base}/leave?tab=approvals&request={leave_request_id}"


# --------------------------------------------------------------------------- #
# Recipient resolution                                                        #
# --------------------------------------------------------------------------- #
class _AuthorityCache:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self._cache: dict[uuid.UUID, ApprovalAuthority] = {}

    def get(self, user: User) -> ApprovalAuthority:
        if user.id not in self._cache:
            self._cache[user.id] = compute_approval_authority(self.db, user, self.settings)
        return self._cache[user.id]


def candidate_recipients(db: Session, client_ids: set[uuid.UUID]) -> list[User]:
    """Users holding an active customer relationship (portal or derived Client
    Manager) to one of these clients. Authority is checked separately."""
    if not client_ids:
        return []
    user_ids = {
        r[0]
        for r in db.query(UserClientAssignment.user_id).filter(
            UserClientAssignment.client_id.in_(client_ids),
            UserClientAssignment.status == STATUS_ACTIVE,
            UserClientAssignment.assignment_type.in_((CLIENT_USER, CLIENT_MANAGER)),
        )
    }
    user_ids |= {
        r[0]
        for r in db.query(DerivedAccessGrant.user_id).filter(
            DerivedAccessGrant.client_id.in_(client_ids),
            DerivedAccessGrant.status == GRANT_ACTIVE,
            DerivedAccessGrant.kind == KIND_CLIENT_MANAGER,
        )
    }
    if not user_ids:
        return []
    return db.query(User).filter(User.id.in_(user_ids), User.is_active == true()).all()


def recipients_for(db: Session, request: LeaveRequest, cache: _AuthorityCache) -> list[User]:
    """Effective-permission + scoped-relationship recipients (v2.30.0): only
    users whose own Client User / Client Manager / derived Client Manager
    relationship authorises them for this employee. The Super Administrator
    and an ordinary Portal Administrator are never emailed per request (their
    global access is not a relationship). Synthetic requests have none."""
    if is_synthetic(request.bamboo_request_id):
        return []
    employee = db.get(Employee, request.employee_id)
    if not employee_is_eligible(employee):
        return []
    clients = current_client_ids(db, employee.id)
    out = []
    for user in candidate_recipients(db, clients):
        authority = cache.get(user)
        # Customer relationship authority only - a Super Administrator who also
        # happens to hold a relationship is still notified for that relationship.
        ctx = ApprovalAuthority(user_id=user.id, per_client=authority.per_client).client_context(
            employee.id, clients, preferred=request.client_id
        )
        if ctx is not None:
            out.append(user)
    return out


def _pending_requests(db: Session) -> list[LeaveRequest]:
    # Synthetic test requests can never produce an email (v2.30.0, defence in depth).
    return (
        db.query(LeaveRequest)
        .filter(LeaveRequest.status == STATUS_REQUESTED)
        .filter(~LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX))
        .all()
    )


# --------------------------------------------------------------------------- #
# Queueing (called from the sync, LIVE mode only)                             #
# --------------------------------------------------------------------------- #
def _insert(db: Session, request: LeaveRequest, user: User, status: str, *, reason: str = "") -> bool:
    version = request.request_version or ""
    exists = (
        db.query(LeaveApprovalNotification.id)
        .filter(
            LeaveApprovalNotification.leave_request_id == request.id,
            LeaveApprovalNotification.recipient_user_id == user.id,
            LeaveApprovalNotification.request_version == version,
        )
        .first()
    )
    if exists:
        return False
    try:
        with db.begin_nested():
            db.add(
                LeaveApprovalNotification(
                    leave_request_id=request.id,
                    recipient_user_id=user.id,
                    request_version=version,
                    status=status,
                    attempts=0,
                    last_error=reason,
                )
            )
    except IntegrityError:
        return False
    return True


def obsolete_stale_notifications(db: Session) -> int:
    """A pending notification for a request that is no longer requested, or
    whose version changed, is never sent."""
    count = 0
    rows = (
        db.query(LeaveApprovalNotification, LeaveRequest)
        .join(LeaveRequest, LeaveRequest.id == LeaveApprovalNotification.leave_request_id)
        .filter(LeaveApprovalNotification.status == NOTIFY_PENDING)
        .all()
    )
    for notif, request in rows:
        if request.status != STATUS_REQUESTED or (request.request_version or "") != notif.request_version:
            notif.status = NOTIFY_SKIPPED
            notif.last_error = "request_no_longer_actionable"
            count += 1
    return count


def emails_effective(settings: Settings) -> bool:
    """Approval emails are actionable only while the approval page exists AND
    a decision can actually be written back to BambooHR (v2.31.0)."""
    return bool(
        settings.leave_approval_notifications_enabled
        and settings.leave_approval_ui_enabled
        and settings.bamboo_leave_writeback_enabled
    )


def approval_possible(settings: Settings, request: LeaveRequest) -> bool:
    """False when the write-back guard would refuse every decision on this
    request in this environment (e.g. a DEV/UAT request outside the allowlist)."""
    return writeback_refusal(settings, request.bamboo_request_id) is None


def queue_leave_approval_notifications(
    db: Session, settings: Settings, *, actor_user_id: uuid.UUID | None = None
) -> QueueResult:
    """Never commits - runs inside the sync transaction."""
    result = QueueResult()
    result.obsoleted = obsolete_stale_notifications(db)
    if not emails_effective(settings):
        return result
    cache = _AuthorityCache(db, settings)
    baseline_done = bool((get_runtime_config(db, CONFIG_BASELINE, settings.environment) or {}).get("established"))
    unroutable: list[LeaveRequest] = []
    for request in _pending_requests(db):
        employee = db.get(Employee, request.employee_id)
        if not employee_is_eligible(employee):
            continue
        recipients = recipients_for(db, request, cache)
        if not recipients:
            unroutable.append(request)
            continue
        possible = approval_possible(settings, request)
        for user in recipients:
            if not baseline_done:
                if _insert(db, request, user, NOTIFY_BASELINE):
                    result.baseline += 1
            elif not possible:
                if _insert(db, request, user, NOTIFY_SKIPPED, reason=SUPPRESSED_APPROVAL_NOT_POSSIBLE):
                    result.suppressed += 1
            elif _insert(db, request, user, NOTIFY_PENDING):
                result.queued += 1
    if not baseline_done:
        set_runtime_config(
            db, CONFIG_BASELINE, settings.environment,
            {"established": True, "at": datetime.now(UTC).isoformat(), "baseline_rows": result.baseline},
        )
        result.status = "baseline_established"
        # Historical unroutable requests are recorded as reported, not digested.
        _remember_unroutable(db, settings, unroutable)
        result.unroutable = len(unroutable)
        return result
    result.status = "queued"
    new_unroutable = _new_unroutable(db, settings, unroutable)
    result.unroutable = len(new_unroutable)
    if new_unroutable:
        for request in new_unroutable:
            if actor_user_id is not None:
                record_audit_event(
                    db,
                    actor_user_id=actor_user_id,
                    action="leave_approval.notification_unroutable",
                    correlation_id=str(uuid.uuid4()),
                    target_type="leave_request",
                    target_id=str(request.id),
                    details={"bamboo_request_id": request.bamboo_request_id},
                    commit=False,
                )
            else:
                logger.warning("Team Member Leave Approval: no approver for leave request %s", request.id)
        result.digest_sent = _send_unroutable_digest(db, settings, new_unroutable)
        _remember_unroutable(db, settings, new_unroutable)
    return result


def _reported_keys(db: Session, settings: Settings) -> list[str]:
    cfg = get_runtime_config(db, CONFIG_UNROUTABLE_REPORTED, settings.environment) or {}
    return list(cfg.get("keys") or [])


def _key(request: LeaveRequest) -> str:
    raw = f"{request.id}:{request.request_version or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _new_unroutable(db: Session, settings: Settings, requests: list[LeaveRequest]) -> list[LeaveRequest]:
    reported = set(_reported_keys(db, settings))
    return [r for r in requests if _key(r) not in reported]


def _remember_unroutable(db: Session, settings: Settings, requests: list[LeaveRequest]) -> None:
    if not requests:
        return
    keys = list(dict.fromkeys(_reported_keys(db, settings) + [_key(r) for r in requests]))[-_UNROUTABLE_MEMORY:]
    while keys and len(json.dumps({"keys": keys})) > _RUNTIME_VALUE_MAX:
        keys = keys[1:]
    set_runtime_config(db, CONFIG_UNROUTABLE_REPORTED, settings.environment, {"keys": keys})


def _send_unroutable_digest(db: Session, settings: Settings, requests: list[LeaveRequest]) -> bool:
    emails = [e for e in get_notification_recipients(db, settings) if e]
    if not emails:
        return False
    prefix, banner = _env_marker(settings.environment)
    lines = [
        f"- Leave request {r.bamboo_request_id} ({r.start_date} to {r.end_date})" for r in requests[:50]
    ]
    text = (
        "The following Front of House team member leave requests have no Customer Portal approver "
        "(no authorised Client User or Client Manager). They can still be approved in BambooHR.\n\n"
        + "\n".join(lines)
    )
    if banner:
        text = f"{banner}\n\n{text}"
    msg = MailMessage(
        to=emails[0],
        to_list=tuple(dict.fromkeys(emails)),
        subject=f"{prefix}Customer Portal \u2014 Team Member Leave Approval: no approver found",
        html_body="<pre>" + html.escape(text) + "</pre>",
        text_body=text,
        correlation_id="leave-approval-unroutable",
    )
    try:
        build_transport(settings).send(msg)
        return True
    except Exception as exc:  # noqa: BLE001 - a digest failure never breaks the sync
        logger.warning("Team Member Leave Approval unroutable digest not sent: %s", exc)
        return False


# --------------------------------------------------------------------------- #
# Delivery (scheduler job, every 2 minutes)                                   #
# --------------------------------------------------------------------------- #
def _duration_label(request: LeaveRequest) -> str:
    amount = float(request.amount or 0)
    text = f"{amount:g}"
    return f"{text} {request.units or 'hours'}"


def _recipient_client_name(db: Session, settings: Settings, request: LeaveRequest, recipient: User) -> str:
    """The client the RECIPIENT is authorised under for this request - never a
    client of the employee the recipient has no relationship with."""
    employee = db.get(Employee, request.employee_id)
    if employee is None:
        return ""
    authority = compute_approval_authority(db, recipient, settings)
    ctx = ApprovalAuthority(user_id=recipient.id, per_client=authority.per_client).client_context(
        employee.id, current_client_ids(db, employee.id), preferred=request.client_id
    )
    if ctx is None or ctx[0] is None:
        return ""
    client = db.get(Client, ctx[0])
    return client.name if client else ""


def _fmt_date(value) -> str:
    return value.strftime("%d %b %Y") if value else ""


def render_email(db: Session, settings: Settings, request: LeaveRequest, recipient: User) -> MailMessage:
    """v2.31.0 layout. Privacy: never includes employee/manager notes or any
    medical detail - only the team member's name, client, leave type, dates
    and duration the recipient can already see on the approval page."""
    employee = db.get(Employee, request.employee_id)
    leave_type = db.get(LeaveType, request.leave_type_id)
    name = employee_display_name(employee) if employee else "A team member"
    link = portal_link(settings, request.id)
    prefix, banner = _env_marker(settings.environment)
    greeting = resolve_invitation_greeting(email=recipient.email)
    client_name = _recipient_client_name(db, settings, request, recipient)
    type_name = leave_type.name if leave_type else "Leave"
    start = _fmt_date(request.start_date)
    end = _fmt_date(request.end_date)
    duration = _duration_label(request)
    intro = (
        "A team member assigned to your organisation has submitted a leave request that is "
        "awaiting your approval."
    )
    details = [("Team member", name)]
    if client_name:
        details.append(("Client", client_name))
    details += [("Leave type", type_name), ("Start date", start), ("End date", end), ("Duration", duration)]
    esc = html.escape
    banner_html = (
        '<tr><td style="background:#FEF3C7;color:#92400E;padding:10px 32px;font-size:13px;">'
        f"{esc(banner)}</td></tr>"
        if banner else ""
    )
    rows_html = "".join(
        '<tr><td style="padding:6px 12px 6px 0;color:#6b7280;font-size:14px;white-space:nowrap;'
        f'vertical-align:top;">{esc(label)}</td>'
        f'<td style="padding:6px 0;color:#111827;font-size:14px;font-weight:bold;">{esc(value)}</td></tr>'
        for label, value in details
    )
    html_body = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>{esc(SUBJECT)}</title></head>
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,Helvetica,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f5;padding:32px 0;">
<tr><td align="center">
<table width="560" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:12px;overflow:hidden;">
<tr><td style="background:#0f0b0a;padding:24px 32px;">
  <img src="cid:{LOGO_CID}" alt="Dijital Team" height="32" style="display:block;"></td></tr>
{banner_html}
<tr><td style="padding:32px;">
  <h1 style="margin:0 0 16px;font-size:20px;color:#0f0b0a;">New Leave Request Awaiting Approval</h1>
  <p style="margin:0 0 12px;color:#374151;">{esc(greeting)}</p>
  <p style="margin:0 0 20px;color:#374151;">{esc(intro)}</p>
  <table cellpadding="0" cellspacing="0" style="margin:0 0 24px;">{rows_html}</table>
  <a href="{esc(link)}" style="display:inline-block;background:#E84C1E;color:#ffffff;text-decoration:none;
     padding:14px 24px;border-radius:8px;font-weight:bold;font-size:16px;">Review Leave Request</a>
  <p style="margin:24px 0 0;color:#6b7280;font-size:12px;">You will be asked to sign in to the Customer Portal
  and will then be taken straight to this request. The request can also still be approved in BambooHR as usual.</p>
</td></tr></table></td></tr></table></body></html>"""
    text_body = (
        (f"{banner}\n\n" if banner else "")
        + f"{greeting}\n\n{intro}\n\n"
        + "\n".join(f"{label}: {value}" for label, value in details)
        + f"\n\nReview Leave Request: {link}\n\n"
        "You will be asked to sign in to the Customer Portal and will then be taken straight to this request. "
        "The request can also still be approved in BambooHR as usual."
    )
    return MailMessage(
        to=recipient.email,
        subject=f"{prefix}{SUBJECT}",
        html_body=html_body,
        text_body=text_body,
        correlation_id=str(request.id),
        # v2.31.4: in Production the recipient was revalidated just before
        # sending (active, authorised customer relationship, request still
        # pending), so - like merchandise notifications - the message is
        # policy-approved and not refused by the empty env MAIL_ALLOWLIST
        # backstop. DEV/UAT keep the env allowlist as a hard restriction.
        policy_approved=(settings.environment or "").strip().lower() == "prod",
        inline_images=(InlineImage(content_id=LOGO_CID, filename="dijital-team-logo.png", mime="image/png",
                                   data=load_logo_bytes()),),
    )


def recover_stale_sending(db: Session, *, now: datetime | None = None) -> int:
    """A row stuck in ``sending`` (process crashed mid-send) may already have
    been accepted by the transport - never resend it automatically."""
    cutoff = (now or datetime.now(UTC)) - STALE_SENDING_AFTER
    rows = (
        db.query(LeaveApprovalNotification)
        .filter(LeaveApprovalNotification.status == _STATUS_SENDING, LeaveApprovalNotification.updated_at < cutoff)
        .all()
    )
    for row in rows:
        row.status = NOTIFY_FAILED
        row.last_error = "send_outcome_unknown"
    if rows:
        db.commit()
    return len(rows)


def _claim(db: Session, notif_id: uuid.UUID) -> bool:
    res = db.execute(
        update(LeaveApprovalNotification)
        .where(LeaveApprovalNotification.id == notif_id, LeaveApprovalNotification.status == NOTIFY_PENDING)
        .values(status=_STATUS_SENDING)
    )
    db.commit()
    return res.rowcount == 1


def process_leave_approval_notifications(db: Session, settings: Settings) -> DeliveryResult:
    result = DeliveryResult()
    if not emails_effective(settings):
        return result  # queued rows stay queued - never delivered while disabled
    recover_stale_sending(db)
    rows = (
        db.query(LeaveApprovalNotification)
        .filter(LeaveApprovalNotification.status == NOTIFY_PENDING)
        .order_by(LeaveApprovalNotification.created_at)
        .limit(BATCH_LIMIT)
        .all()
    )
    transport = None
    cache = _AuthorityCache(db, settings)
    for row in rows:
        if not _claim(db, row.id):
            continue
        result.processed += 1
        notif = db.get(LeaveApprovalNotification, row.id)
        request = db.get(LeaveRequest, notif.leave_request_id)
        recipient = db.get(User, notif.recipient_user_id)
        reason = ""
        if request is None or request.status != STATUS_REQUESTED:
            reason = "request_no_longer_pending"
        elif (request.request_version or "") != notif.request_version:
            reason = "request_changed"
        elif recipient is None or not recipient.is_active:
            reason = "recipient_inactive"
        elif recipient not in recipients_for(db, request, cache):
            reason = "recipient_not_authorised"
        elif not approval_possible(settings, request):
            reason = SUPPRESSED_APPROVAL_NOT_POSSIBLE
        if reason:
            notif.status = NOTIFY_SKIPPED
            notif.last_error = reason
            db.commit()
            result.skipped += 1
            continue
        notif.attempts = (notif.attempts or 0) + 1
        try:
            transport = transport or build_transport(settings)
            transport.send(render_email(db, settings, request, recipient))
        except Exception as exc:  # noqa: BLE001 - recorded, retried up to MAX_ATTEMPTS
            notif.last_error = f"{type(exc).__name__}: {str(exc)[:400]}"
            notif.status = NOTIFY_FAILED if notif.attempts >= MAX_ATTEMPTS else NOTIFY_PENDING
            db.commit()
            result.failed += 1
            result.errors.append(notif.last_error)
            continue
        notif.status = NOTIFY_SENT
        notif.sent_at = datetime.now(UTC)
        notif.last_error = ""
        db.commit()
        result.sent += 1
    return result


__all__ = [
    "SUBJECT",
    "approval_possible",
    "candidate_recipients",
    "emails_effective",
    "portal_link",
    "process_leave_approval_notifications",
    "queue_leave_approval_notifications",
    "recipients_for",
    "recover_stale_sending",
    "render_email",
]
