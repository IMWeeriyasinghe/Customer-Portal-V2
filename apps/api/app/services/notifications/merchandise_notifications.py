# ruff: noqa: RUF001
"""
Merchandise notification processor (v2.25.0).

Processes pending MerchandiseNotificationEvent rows with atomic claimed_until
lease to prevent concurrent duplicate delivery across multiple App Service
instances. APScheduler max_instances=1 alone is NOT sufficient across instances.

Event types:
  internal_new_request        — notifies Business Partner (and CC) of a new
                                 submitted merchandise request
  customer_stage_transition   — notifies the customer when their HubSpot ticket
                                 moves to a new stage

Safety invariants:
  - Dev: mail transport is NullMailTransport (MAIL_TRANSPORT=null); nothing
    is actually sent. Status is recorded as "simulated".
  - No MAIL_ALLOWLIST bypass: all recipients must pass the allowlist check.
  - Zero real emails during development: allowlist prevents it at transport.
  - recipient_snapshot stores {"to": [...], "cc": [...]} at creation time.
    NULL means resolve from runtime config at send time (internal_new_request).
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.merchandise_request import (
    MerchandiseRequest,
)
from app.models.notification_event import MerchandiseNotificationEvent
from app.models.stage_transition import MerchandiseStageTransition
from app.services.mail.transport import (
    LOGO_CID,
    InlineImage,
    MailMessage,
    build_transport,
    load_logo_bytes,
)
from app.services.runtime_config import get_notification_recipients

logger = logging.getLogger(__name__)

_BRAND = "Dijital Team Customer Portal"
_CLAIM_DURATION = timedelta(minutes=5)
_MAX_ATTEMPTS = 5
_RETRY_BACKOFF_BASE = timedelta(minutes=2)
_BATCH_LIMIT = 50

# Status constants
_ST_PENDING = "pending"
_ST_PROCESSING = "processing"
_ST_RETRY = "retry"
_ST_SENT = "sent"
_ST_SIMULATED = "simulated"
_ST_SKIPPED = "skipped"
_ST_FAILED = "failed"


@dataclass
class NotificationResult:
    processed: int = 0
    sent: int = 0
    simulated: int = 0
    skipped: int = 0
    errors: int = 0


def _logo_image() -> InlineImage:
    return InlineImage(
        content_id=LOGO_CID,
        filename="dijital-team-logo.png",
        mime="image/png",
        data=load_logo_bytes(),
    )


def _new_request_html(req: MerchandiseRequest, portal_url: str) -> str:
    item_label = req.item_key  # fallback
    try:
        from app.services.merchandise_catalogue import ITEM_LABELS
        item_label = ITEM_LABELS.get(req.item_key, req.item_key)
    except Exception:  # noqa: BLE001
        pass
    display_name = req.custom_item_name or item_label
    request_url = f"{portal_url}/admin/merchandise-requests/{req.id}" if portal_url else ""
    link_html = (
        f'<a href="{request_url}" style="color:#E84C1E;">View request →</a>'
        if request_url else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>New Merchandise Request – {req.reference}</title></head>  # noqa: RUF001 E501
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,Helvetica,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f5;padding:32px 0;">
<tr><td align="center">
<table width="560" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:12px;overflow:hidden;">
<tr><td style="background:#0f0b0a;padding:24px 32px;">
  <img src="cid:{LOGO_CID}" alt="Dijital Team" height="32" style="display:block;">
</td></tr>
<tr><td style="padding:32px;">
  <h1 style="margin:0 0 16px;font-size:20px;color:#0f0b0a;">New Merchandise Request</h1>
  <p style="margin:0 0 8px;color:#374151;">
    <strong>Reference:</strong> {req.reference}
  </p>
  <p style="margin:0 0 8px;color:#374151;">
    <strong>Item:</strong> {display_name}
  </p>
  <p style="margin:0 0 8px;color:#374151;">
    <strong>Quantity:</strong> {req.quantity or 1}
  </p>
  <p style="margin:0 0 8px;color:#374151;">
    <strong>Requested by:</strong> {req.requester_name} ({req.requester_email})
  </p>
  <p style="margin:0 0 24px;color:#374151;">
    <strong>Submitted:</strong> {(req.submitted_at or req.created_at).strftime("%d %b %Y %H:%M UTC")}
  </p>
  {link_html}
</td></tr>
<tr><td style="background:#f9fafb;padding:16px 32px;font-size:12px;color:#9ca3af;border-top:1px solid #e5e7eb;">
  This notification was sent by the {_BRAND}. Do not reply to this email.
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""


def _new_request_text(req: MerchandiseRequest) -> str:
    try:
        from app.services.merchandise_catalogue import ITEM_LABELS
        item_label = ITEM_LABELS.get(req.item_key, req.item_key)
    except Exception:  # noqa: BLE001
        item_label = req.item_key
    display_name = req.custom_item_name or item_label
    return (
        f"NEW MERCHANDISE REQUEST\n\n"
        f"Reference: {req.reference}\n"
        f"Item: {display_name}\n"
        f"Quantity: {req.quantity or 1}\n"
        f"Requested by: {req.requester_name} ({req.requester_email})\n"
        f"Submitted: {(req.submitted_at or req.created_at).strftime('%d %b %Y %H:%M UTC')}\n\n"
        f"This notification was sent by the {_BRAND}. Do not reply to this email."
    )


def _stage_transition_html(req: MerchandiseRequest, transition: MerchandiseStageTransition, portal_url: str) -> str:  # noqa: E501
    stage_name = transition.to_stage_name or transition.to_stage
    request_url = f"{portal_url}/services/merchandise" if portal_url else ""
    link_html = (
        f'<a href="{request_url}" style="color:#E84C1E;">View your requests →</a>'
        if request_url else ""
    )
    try:
        from app.services.merchandise_catalogue import ITEM_LABELS
        item_label = ITEM_LABELS.get(req.item_key, req.item_key)
    except Exception:  # noqa: BLE001
        item_label = req.item_key
    display_name = req.custom_item_name or item_label
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Your Merchandise Request – {req.reference}</title></head>  # noqa: RUF001 E501
<body style="margin:0;padding:0;background:#f5f5f5;font-family:Arial,Helvetica,sans-serif;">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f5;padding:32px 0;">
<tr><td align="center">
<table width="560" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:12px;overflow:hidden;">
<tr><td style="background:#0f0b0a;padding:24px 32px;">
  <img src="cid:{LOGO_CID}" alt="Dijital Team" height="32" style="display:block;">
</td></tr>
<tr><td style="padding:32px;">
  <h1 style="margin:0 0 16px;font-size:20px;color:#0f0b0a;">Update on Your Merchandise Request</h1>
  <p style="margin:0 0 16px;color:#374151;">
    Your request <strong>{req.reference}</strong> ({display_name}) has been updated.
  </p>
  <div style="background:#f9fafb;border-radius:8px;padding:16px 20px;margin:0 0 24px;">
  <p style="color:#374151;font-size:14px;margin:0;">
    Status: <strong style="color:#E84C1E;">{stage_name}</strong>
  </p>
  </div>
  {link_html}
</td></tr>
<tr><td style="background:#f9fafb;padding:16px 32px;font-size:12px;color:#9ca3af;border-top:1px solid #e5e7eb;">
  This notification was sent by the {_BRAND}. Do not reply to this email.
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""


def _stage_transition_text(req: MerchandiseRequest, transition: MerchandiseStageTransition) -> str:
    stage_name = transition.to_stage_name or transition.to_stage
    try:
        from app.services.merchandise_catalogue import ITEM_LABELS
        item_label = ITEM_LABELS.get(req.item_key, req.item_key)
    except Exception:  # noqa: BLE001
        item_label = req.item_key
    display_name = req.custom_item_name or item_label
    return (
        f"UPDATE ON YOUR MERCHANDISE REQUEST\n\n"
        f"Your request {req.reference} ({display_name}) has been updated.\n"
        f"Status: {stage_name}\n\n"
        f"This notification was sent by the {_BRAND}. Do not reply to this email."
    )


def _claim_batch(db: Session, worker_id: str, now: datetime, limit: int) -> list[MerchandiseNotificationEvent]:
    """Atomically claim up to `limit` processable events."""
    claim_until = now + _CLAIM_DURATION
    stale_cutoff = now - _CLAIM_DURATION

    claimable = (
        db.query(MerchandiseNotificationEvent)
        .filter(
            MerchandiseNotificationEvent.status.in_([_ST_PENDING, _ST_RETRY]),
            (
                MerchandiseNotificationEvent.claimed_until.is_(None)
                | (MerchandiseNotificationEvent.claimed_until < stale_cutoff)
            ),
            (
                MerchandiseNotificationEvent.retry_after.is_(None)
                | (MerchandiseNotificationEvent.retry_after <= now)
            ),
            MerchandiseNotificationEvent.attempts < _MAX_ATTEMPTS,
        )
        .order_by(MerchandiseNotificationEvent.created_at.asc())
        .limit(limit)
        .all()
    )
    if not claimable:
        return []

    ids = [e.id for e in claimable]
    db.execute(
        update(MerchandiseNotificationEvent)
        .where(MerchandiseNotificationEvent.id.in_(ids))
        .where(
            MerchandiseNotificationEvent.status.in_([_ST_PENDING, _ST_RETRY]),
            (
                MerchandiseNotificationEvent.claimed_until.is_(None)
                | (MerchandiseNotificationEvent.claimed_until < stale_cutoff)
            ),
        )
        .values(status=_ST_PROCESSING, claimed_until=claim_until, worker_id=worker_id)
    )
    db.flush()
    # Re-fetch to verify we actually claimed them (concurrent workers may have beaten us).
    return (
        db.query(MerchandiseNotificationEvent)
        .filter(
            MerchandiseNotificationEvent.id.in_(ids),
            MerchandiseNotificationEvent.worker_id == worker_id,
            MerchandiseNotificationEvent.status == _ST_PROCESSING,
        )
        .all()
    )


def _process_event(
    db: Session,
    event: MerchandiseNotificationEvent,
    settings: Settings,
    worker_id: str,
    now: datetime,
) -> str:
    """Process one event. Returns the terminal or retry status string."""
    transport = build_transport(settings)
    portal_url = settings.portal_public_url or ""

    req = db.get(MerchandiseRequest, event.source_id)
    if req is None:
        return _ST_SKIPPED

    if event.event_type == "internal_new_request":
        # Resolve recipients at send time (snapshot may be null for this type).
        if event.recipient_snapshot:
            try:
                snap = json.loads(event.recipient_snapshot)
                to_list: list[str] = snap.get("to") or []
                cc_list: list[str] = snap.get("cc") or []
            except Exception:  # noqa: BLE001
                to_list, cc_list = [], []
        else:
            recipients = get_notification_recipients(db, settings)
            to_list = recipients.get("to") or []
            cc_list = recipients.get("cc") or []

        if not to_list:
            return _ST_SKIPPED

        subject = f"New Merchandise Request – {req.reference}"
        html_body = _new_request_html(req, portal_url)
        text_body = _new_request_text(req)

        delivered: list[str] = []
        any_error = False
        for recipient in to_list:
            msg = MailMessage(
                to=recipient,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                correlation_id=str(event.id),
                policy_approved=True,
                cc=tuple(cc_list),
                inline_images=(_logo_image(),),
            )
            try:
                result = transport.send(msg)
                if result.status in ("submitted", "logged"):
                    delivered.append(recipient)
            except Exception as exc:  # noqa: BLE001
                logger.warning("notification send failed for %s: %s", recipient, exc)
                any_error = True

        if not delivered and any_error:
            return _ST_RETRY
        event.delivered_to = json.dumps({"to": delivered, "cc": cc_list})
        event.sent_at = now
        return _ST_SIMULATED if transport.name == "null" else _ST_SENT

    elif event.event_type == "customer_stage_transition":
        if event.transition_id is None:
            return _ST_SKIPPED
        transition = db.get(MerchandiseStageTransition, event.transition_id)
        if transition is None:
            return _ST_SKIPPED

        # Recipient snapshot is required for customer events (set at queue time).
        if not event.recipient_snapshot:
            return _ST_SKIPPED
        try:
            snap = json.loads(event.recipient_snapshot)
            to_list = snap.get("to") or []
            cc_list = snap.get("cc") or []
        except Exception:  # noqa: BLE001
            return _ST_SKIPPED

        if not to_list:
            return _ST_SKIPPED

        stage_name = transition.to_stage_name or transition.to_stage
        subject = f"Your Merchandise Request – {req.reference} – {stage_name}"
        html_body = _stage_transition_html(req, transition, portal_url)
        text_body = _stage_transition_text(req, transition)

        delivered = []
        any_error = False
        for recipient in to_list:
            msg = MailMessage(
                to=recipient,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                correlation_id=str(event.id),
                policy_approved=True,
                cc=tuple(cc_list),
                inline_images=(_logo_image(),),
            )
            try:
                result = transport.send(msg)
                if result.status in ("submitted", "logged"):
                    delivered.append(recipient)
            except Exception as exc:  # noqa: BLE001
                logger.warning("notification send failed for %s: %s", recipient, exc)
                any_error = True

        if not delivered and any_error:
            return _ST_RETRY
        event.delivered_to = json.dumps({"to": delivered, "cc": cc_list})
        event.sent_at = now
        return _ST_SIMULATED if transport.name == "null" else _ST_SENT

    else:
        logger.warning("unknown notification event_type=%s id=%s", event.event_type, event.id)
        return _ST_SKIPPED


def process_pending_notifications(db: Session, settings: Settings) -> NotificationResult:
    """Entry point called by the scheduler job every 2 minutes."""
    result = NotificationResult()
    worker_id = str(uuid.uuid4())
    now = datetime.now(UTC)

    events = _claim_batch(db, worker_id, now, _BATCH_LIMIT)
    for event in events:
        result.processed += 1
        event.attempts += 1
        try:
            final_status = _process_event(db, event, settings, worker_id, now)
        except Exception as exc:
            logger.exception("notification processor unexpected error for event %s", event.id)
            final_status = _ST_RETRY
            event.last_error = str(exc)[:500]

        if final_status == _ST_RETRY:
            backoff = _RETRY_BACKOFF_BASE * (2 ** min(event.attempts - 1, 4))
            event.retry_after = now + backoff
            event.status = _ST_RETRY if event.attempts < _MAX_ATTEMPTS else _ST_FAILED
            result.errors += 1
        else:
            event.status = final_status
            event.claimed_until = None
            if final_status == _ST_SENT:
                result.sent += 1
            elif final_status == _ST_SIMULATED:
                result.simulated += 1
            elif final_status == _ST_SKIPPED:
                result.skipped += 1

    if events:
        db.commit()

    return result
