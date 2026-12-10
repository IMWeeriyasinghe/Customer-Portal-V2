"""
Merchandise request lifecycle (v2.17.0) - every status transition lives here.

Duplicate protection (no request may ever produce two HubSpot tickets):
1. The browser generates one idempotency key per form instance; the column is
   UNIQUE. A double-click, a retry or two concurrent submits of the same form
   resolve to the same row (a concurrent duplicate INSERT hits the constraint
   and re-reads the winner).
2. A new HubSpot attempt is only ever started by an atomic claim:
   UPDATE ... SET status='PENDING' WHERE id=:id AND status IN (<claimable>)
   - only the request that wins rowcount==1 calls HubSpot.
3. Ambiguous outcomes (timeout, 5xx, dropped connection, a PENDING row older
   than the in-flight window) become UNCERTAIN and are NEVER retried
   automatically. Reconciliation searches HubSpot for the portal reference:
   found -> SUBMITTED; not found -> stays UNCERTAIN, because search is
   eventually consistent and a negative result does not prove no ticket
   exists. An administrator verifies in HubSpot and either links the ticket
   or releases the request for a retry (FAILED) - both audited.

A success outcome is only reported after HubSpot returned the ticket id
(SUBMITTED), or when ticket creation is deliberately disabled for the
environment (RECORDED_ONLY, which the UI words as "recorded, not sent").
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.hubspot.client import (
    HubSpotAmbiguousOutcome,
    HubSpotDefiniteFailure,
    HubSpotError,
    RequesterNotAllowedTransport,
    TicketDraft,
    TicketTransport,
)
from app.models.client import Client
from app.models.merchandise_catalogue import MerchandiseRequestArtwork
from app.models.merchandise_request import (
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RECORDED_ONLY,
    STATUS_SUBMITTED,
    STATUS_UNCERTAIN,
    MerchandiseRequest,
)
from app.models.notification_event import MerchandiseNotificationEvent
from app.models.user import User
from app.services.audit import record_audit_event
from app.services.display_name import resolve_display_name
from app.services.merchandise_catalogue import DETAIL_LABELS, MerchandiseItem
from app.services.runtime_config import get_hubspot_owner_id

logger = logging.getLogger(__name__)


class MerchandiseConflict(Exception):
    """Idempotency key reused for a different request (or by another user)."""


@dataclass(frozen=True)
class SubmitOutcome:
    request: MerchandiseRequest
    # True when this call created/attempted (201); False for a pure replay of
    # an already-settled request (200).
    created: bool


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _item_title(req: MerchandiseRequest, item: MerchandiseItem) -> str:
    snap = req.product_snapshot or {}
    if snap.get("product_name"):
        base = f"{item.label}: {snap['product_name']} ({snap.get('variant_label') or 'Standard'})"
    else:
        base = f"{item.label}: {req.custom_item_name}" if req.custom_item_name else item.label
    return f"{base} x {req.quantity}" if (req.quantity or 1) > 1 else base


def _product_lines(req: MerchandiseRequest) -> list[str]:
    """Branded Merchandise specification, from the immutable snapshot."""
    snap = req.product_snapshot or {}
    if not snap.get("product_name"):
        return []
    lines = [f"Product: {snap['product_name']}", f"Product type: {snap.get('product_type') or '-'}"]
    if snap.get("product_sku"):
        lines.append(f"Product SKU: {snap['product_sku']}")
    lines.append(f"Variant: {snap.get('variant_label') or 'Standard'}")
    if snap.get("size"):
        lines.append(f"Size: {snap['size']}")
    if snap.get("colour"):
        lines.append(f"Colour: {snap['colour']}")
    if snap.get("variant_sku"):
        lines.append(f"Variant SKU: {snap['variant_sku']}")
    for label, value in (snap.get("measurements_cm") or {}).items():
        lines.append(f"{label}: {value:g} cm")
    return lines


def _artwork_lines(req: MerchandiseRequest, artwork: MerchandiseRequestArtwork | None) -> list[str]:
    """A reference only - never a storage URL: staff open the file from
    Management → Merchandise Requests, where access is authorization-checked."""
    if artwork is None:
        return []
    return [
        f"Branding artwork: {artwork.original_filename} "
        f"({artwork.size_bytes // 1024 or 1} KB, {artwork.content_type})"
        f" - open it in Customer Portal V2 → Management → Merchandise Requests ({req.reference}).",
    ]


TEST_TICKET_PREFIX = "[TEST - CUSTOMER PORTAL V2]"
TEST_TICKET_BANNER = "Integration validation only - not a real customer request."


def _ticket_draft(
    req: MerchandiseRequest,
    client_name: str,
    item: MerchandiseItem,
    artwork: MerchandiseRequestArtwork | None = None,
    *,
    test: bool = False,
    portal_base_url: str = "",
    owner_id: str | None = None,
) -> TicketDraft:
    """Ticket text built only from the immutable request row. The requester
    is the authenticated submitter recorded at submission - never a View-As
    operator, administrator or the integration's service identity.

    v2.25.0: human-readable subject and structured content sections.
    """
    submitted = _aware(req.created_at) or _now()
    submitted_str = submitted.strftime("%-d %b %Y, %H:%M UTC")

    # Build ORDER section
    snap = req.product_snapshot or {}
    order_lines = [
        f"Item:         {item.label}",
    ]
    if snap.get("product_name"):
        order_lines.append(f"Product:      {snap['product_name']}")
    if snap.get("size"):
        order_lines.append(f"Size:         {snap['size']}")
    if snap.get("colour"):
        order_lines.append(f"Colour:       {snap['colour']}")
    if snap.get("measurements_cm"):
        for meas_label, meas_val in snap["measurements_cm"].items():
            # Format as integer when value is whole number (e.g. 130 not 130.0)
            try:
                display_val = int(meas_val) if float(meas_val) == int(float(meas_val)) else meas_val
            except (TypeError, ValueError):
                display_val = meas_val
            order_lines.append(f"{meas_label}: {display_val} cm")
    if req.custom_item_name:
        order_lines.append(f"Item name:    {req.custom_item_name}")
    for label, value in (req.details or {}).items():
        order_lines.append(f"{DETAIL_LABELS.get(label, label)}: {value}")
    order_lines.append(f"Quantity:     {req.quantity or 1}")

    # Build BRANDING section (branded items only)
    branding_lines: list[str] = []
    if artwork is not None:
        branding_lines.append(f"Has artwork:  Yes ({artwork.original_filename})")
        branding_lines.append(
            f"              View file: Customer Portal V2 → Management → Merchandise Requests ({req.reference})"
        )
    elif snap.get("product_name"):
        branding_lines.append("Has artwork:  No")

    if req.comment:
        branding_lines.append(f"Comment:      {req.comment}")

    # Admin portal link
    admin_link = ""
    if portal_base_url:
        admin_link = f"\n[View in Customer Portal Admin → {portal_base_url}/admin/merchandise-requests/{req.id}]"

    sections = [
        *([TEST_TICKET_BANNER, ""] if test else []),
        "REQUEST DETAILS",
        f"Reference:    {req.reference}",
        f"Submitted:    {submitted_str}",
        f"Submitted by: {req.requester_name} ({req.requester_email})",
        f"Client:       {client_name}",
        "",
        "ORDER",
        *order_lines,
    ]

    if branding_lines:
        sections += ["", "BRANDING", *branding_lines]

    if admin_link:
        sections.append(admin_link)

    # Human-readable subject: "Merchandise Request - {reference} - {item} ({client})", en dashes
    item_display = snap.get("product_name") or req.custom_item_name or item.label
    subject_body = f"Merchandise Request – {req.reference} – {item_display} ({client_name})"  # noqa: RUF001
    return TicketDraft(
        reference=req.reference,
        subject=f"{TEST_TICKET_PREFIX} {subject_body}" if test else subject_body,
        content="\n".join(sections),
        owner_id=owner_id,
    )


def _audit(db: Session, actor_id: uuid.UUID, action: str, req: MerchandiseRequest, **details) -> None:
    record_audit_event(
        db,
        actor_user_id=actor_id,
        action=action,
        correlation_id=str(req.id),
        target_type="merchandise_request",
        target_id=str(req.id),
        details={
            "reference": req.reference,
            "client_id": str(req.client_id),
            "item": req.item_key,
            "quantity": req.quantity,
            "details": dict(req.details or {}),
            **(
                {
                    "product_id": str(req.product_id),
                    "variant_id": str(req.variant_id),
                    "product": (req.product_snapshot or {}).get("product_name"),
                    "variant": (req.product_snapshot or {}).get("variant_label"),
                }
                if req.product_id
                else {}
            ),
            "status": req.status,
            **details,
        },
        commit=False,
    )


def _claim(db: Session, req_id: uuid.UUID, from_statuses: tuple[str, ...]) -> bool:
    """Atomically move a request into PENDING; only the winner may call HubSpot."""
    result = db.execute(
        update(MerchandiseRequest)
        .where(MerchandiseRequest.id == req_id, MerchandiseRequest.status.in_(from_statuses))
        .values(status=STATUS_PENDING, last_attempt_at=_now())
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result.rowcount == 1


def _attempt(
    db: Session,
    req: MerchandiseRequest,
    *,
    client_name: str,
    item: MerchandiseItem,
    transport: TicketTransport,
    actor_id: uuid.UUID,
    test_tickets: bool = False,
    settings: Settings | None = None,
    portal_base_url: str = "",
) -> MerchandiseRequest:
    """Run one ticket attempt for a request this caller has claimed (PENDING)."""
    db.refresh(req)
    req.attempt_count = (req.attempt_count or 0) + 1
    req.last_attempt_at = _now()
    db.commit()
    try:
        artwork = (
            db.query(MerchandiseRequestArtwork).filter(MerchandiseRequestArtwork.request_id == req.id).first()
        )
        owner_id = get_hubspot_owner_id(db, settings) if settings is not None else None
        ticket_id = transport.create_ticket(
            _ticket_draft(req, client_name, item, artwork, test=test_tickets,
                          portal_base_url=portal_base_url, owner_id=owner_id)
        )
    except HubSpotDefiniteFailure as exc:
        req.status, req.last_error_code, req.last_error = STATUS_FAILED, exc.code, exc.message
        _audit(db, actor_id, "merchandise_request.failed", req, error_code=exc.code)
        db.commit()
        logger.warning("merchandise %s: HubSpot definite failure (%s)", req.reference, exc.code)
        return req
    except HubSpotAmbiguousOutcome as exc:
        req.status, req.last_error_code, req.last_error = STATUS_UNCERTAIN, exc.code, exc.message
        _audit(db, actor_id, "merchandise_request.uncertain", req, error_code=exc.code)
        db.commit()
        logger.error(
            "merchandise %s: HubSpot outcome UNKNOWN (%s) - needs reconciliation", req.reference, exc.code
        )
        return req
    except Exception:  # an unexpected error is treated as ambiguous, never retried
        req.status, req.last_error_code = STATUS_UNCERTAIN, "unexpected_error"
        req.last_error = "An unexpected error occurred while contacting HubSpot."
        _audit(db, actor_id, "merchandise_request.uncertain", req, error_code="unexpected_error")
        db.commit()
        logger.exception("merchandise %s: unexpected error during ticket creation", req.reference)
        return req

    now = _now()
    if ticket_id is None:
        req.status, req.submitted_at = STATUS_RECORDED_ONLY, now
        req.last_error_code = req.last_error = None
        _audit(db, actor_id, "merchandise_request.recorded", req, transport=transport.name)
    else:
        req.status, req.hubspot_ticket_id, req.submitted_at = STATUS_SUBMITTED, ticket_id, now
        req.last_error_code = req.last_error = None
        _audit(db, actor_id, "merchandise_request.submitted", req, hubspot_ticket_id=ticket_id)
    db.commit()
    if ticket_id is not None:
        _link_records(db, req, transport=transport, actor_id=actor_id)
    return req


def _link_records(
    db: Session, req: MerchandiseRequest, *, transport: TicketTransport, actor_id: uuid.UUID
) -> None:
    """
    v2.21.0: best-effort HubSpot Contact/Company association, strictly AFTER
    the ticket id is committed. Never changes the request's status and never
    raises - a missing or failed link is recorded for staff, not retried.
    """
    link = getattr(transport, "link_records", None)
    if link is None:
        return
    try:
        result = link(req.hubspot_ticket_id, req.requester_email)
        _audit(db, actor_id, "merchandise_request.hubspot_linked", req, **result.as_audit())
        db.commit()
    except Exception:  # noqa: BLE001 - the ticket already exists; never surface a link problem as a failure
        db.rollback()
        logger.warning("merchandise %s: HubSpot record linking skipped after an error", req.reference)


def reconcile(
    db: Session, req: MerchandiseRequest, *, transport: TicketTransport, actor_id: uuid.UUID
) -> MerchandiseRequest:
    """Look for an UNCERTAIN request's ticket. Found -> SUBMITTED; otherwise it
    stays UNCERTAIN (a negative search is not proof that no ticket exists)."""
    if req.status != STATUS_UNCERTAIN:
        return req
    try:
        ticket_id = transport.find_ticket_by_reference(req.reference)
    except HubSpotError as exc:
        logger.warning("merchandise %s: reconcile search failed (%s)", req.reference, exc.code)
        return req
    req.reconciled_at = _now()
    if ticket_id:
        req.status, req.hubspot_ticket_id = STATUS_SUBMITTED, ticket_id
        req.submitted_at = req.submitted_at or req.reconciled_at
        req.last_error_code = req.last_error = None
        _audit(db, actor_id, "merchandise_request.reconciled", req, hubspot_ticket_id=ticket_id)
    db.commit()
    if ticket_id:
        _link_records(db, req, transport=transport, actor_id=actor_id)
    return req


def _expire_stale_pending(db: Session, req: MerchandiseRequest, settings: Settings, actor_id: uuid.UUID) -> None:
    """A PENDING row past the in-flight window has an unknown outcome."""
    started = _aware(req.last_attempt_at) or _aware(req.created_at)
    if (
        req.status == STATUS_PENDING
        and started
        and _now() - started > timedelta(seconds=settings.merchandise_inflight_seconds)
    ):
        req.status, req.last_error_code = STATUS_UNCERTAIN, "stale_pending"
        req.last_error = "The request was interrupted before HubSpot's answer was received."
        _audit(db, actor_id, "merchandise_request.uncertain", req, error_code="stale_pending")
        db.commit()


def _queue_internal_new_request_notification(db: Session, req: MerchandiseRequest) -> None:
    """Queue an internal_new_request notification event (idempotent)."""
    idempotency_key = f"internal_new_request:{req.id}"
    existing = (
        db.query(MerchandiseNotificationEvent)
        .filter(MerchandiseNotificationEvent.idempotency_key == idempotency_key)
        .first()
    )
    if existing is not None:
        return
    db.add(MerchandiseNotificationEvent(
        event_type="internal_new_request",
        source_id=req.id,
        transition_id=None,
        idempotency_key=idempotency_key,
        status="pending",
        recipient_snapshot=None,  # resolved from runtime config at send time
        attempts=0,
    ))


def submit_request(
    db: Session,
    *,
    actor: User,
    client: Client,
    item: MerchandiseItem,
    comment: str | None,
    idempotency_key: uuid.UUID,
    quantity: int = 1,
    custom_item_name: str | None = None,
    details: dict[str, str] | None = None,
    product_id: uuid.UUID | None = None,
    variant_id: uuid.UUID | None = None,
    product_snapshot: dict | None = None,
    artwork: MerchandiseRequestArtwork | None = None,
    transport: TicketTransport,
    settings: Settings,
) -> SubmitOutcome:
    if not settings.hubspot_requester_allowed(actor.email):
        # v2.21.0 controlled testing: only named requesters may create a live
        # ticket outside prod; everyone else is recorded only.
        transport = RequesterNotAllowedTransport()
    existing = db.query(MerchandiseRequest).filter(MerchandiseRequest.idempotency_key == idempotency_key).first()
    if existing is None:
        req = MerchandiseRequest(
            idempotency_key=idempotency_key,
            client_id=client.id,
            requester_user_id=actor.id,
            requester_name=resolve_display_name(None, actor.display_name, None, None, actor.email)[:256],
            requester_email=actor.email,
            item_key=item.key,
            comment=comment,
            quantity=quantity,
            custom_item_name=custom_item_name,
            details=details or None,
            product_id=product_id,
            variant_id=variant_id,
            product_snapshot=product_snapshot,
            status=STATUS_PENDING,
            attempt_count=0,
            environment=settings.environment,
            last_attempt_at=_now(),
        )
        db.add(req)
        try:
            if artwork is not None:
                db.flush()
                artwork.request_id = req.id
            db.commit()
        except IntegrityError:
            # A concurrent submit of the same form won the insert: replay it.
            db.rollback()
            existing = (
                db.query(MerchandiseRequest).filter(MerchandiseRequest.idempotency_key == idempotency_key).one()
            )
        else:
            result_req = _attempt(
                    db,
                    req,
                    client_name=client.name,
                    item=item,
                    transport=transport,
                    actor_id=actor.id,
                    test_tickets=settings.hubspot_test_tickets,
                    settings=settings,
                    portal_base_url=getattr(settings, "portal_base_url", ""),
                )
            # v2.25.0: set notification_eligible_since on SUBMITTED requests
            # (prevents retrospective notifications for historical/reconciled records).
            if result_req.status == STATUS_SUBMITTED:
                result_req.notification_eligible_since = _now()
                _queue_internal_new_request_notification(db, result_req)
                db.commit()
            return SubmitOutcome(result_req, created=True)

    # ---- replay of an existing key --------------------------------------
    if (
        existing.requester_user_id != actor.id
        or existing.client_id != client.id
        or existing.item_key != item.key
        or (existing.quantity or 1) != quantity
        or (existing.custom_item_name or None) != custom_item_name
        or (existing.details or {}) != (details or {})
        or existing.product_id != product_id
        or existing.variant_id != variant_id
        or _attached_artwork_id(db, existing.id) != (artwork.id if artwork else None)
    ):
        raise MerchandiseConflict()
    _expire_stale_pending(db, existing, settings, actor.id)
    if existing.status == STATUS_UNCERTAIN:
        reconcile(db, existing, transport=transport, actor_id=actor.id)
        return SubmitOutcome(existing, created=False)
    if existing.status == STATUS_FAILED and _claim(db, existing.id, (STATUS_FAILED,)):
        retry_result = _attempt(
            db,
            existing,
            client_name=client.name,
            item=item,
            transport=transport,
            actor_id=actor.id,
            test_tickets=settings.hubspot_test_tickets,
            settings=settings,
            portal_base_url=getattr(settings, "portal_base_url", ""),
        )
        if retry_result.status == STATUS_SUBMITTED and retry_result.notification_eligible_since is None:
            retry_result.notification_eligible_since = _now()
            _queue_internal_new_request_notification(db, retry_result)
            db.commit()
        return SubmitOutcome(retry_result, created=True)
    db.refresh(existing)
    return SubmitOutcome(existing, created=False)


def _attached_artwork_id(db: Session, request_id: uuid.UUID) -> uuid.UUID | None:
    row = db.query(MerchandiseRequestArtwork.id).filter(MerchandiseRequestArtwork.request_id == request_id).first()
    return row[0] if row else None


def requests_in_last_hour(db: Session, user_id: uuid.UUID) -> int:
    since = _now() - timedelta(hours=1)
    return (
        db.query(func.count(MerchandiseRequest.id))
        .filter(MerchandiseRequest.requester_user_id == user_id, MerchandiseRequest.created_at >= since)
        .scalar()
        or 0
    )


def admin_release_for_retry(db: Session, req: MerchandiseRequest, *, actor_id: uuid.UUID, note: str) -> bool:
    """An administrator confirmed in HubSpot that no ticket exists: allow the
    requester to retry (UNCERTAIN -> FAILED). Atomic; audited."""
    result = db.execute(
        update(MerchandiseRequest)
        .where(MerchandiseRequest.id == req.id, MerchandiseRequest.status == STATUS_UNCERTAIN)
        .values(
            status=STATUS_FAILED,
            last_error_code="released_by_admin",
            last_error="Confirmed by Dijital Team that no ticket was created; you can submit again.",
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.refresh(req)
    _audit(db, actor_id, "merchandise_request.released_for_retry", req, note=note[:300])
    db.commit()
    return True


def admin_link_ticket(
    db: Session, req: MerchandiseRequest, *, actor_id: uuid.UUID, ticket_id: str, note: str
) -> bool:
    """An administrator found the ticket in HubSpot: record it (UNCERTAIN -> SUBMITTED)."""
    result = db.execute(
        update(MerchandiseRequest)
        .where(MerchandiseRequest.id == req.id, MerchandiseRequest.status == STATUS_UNCERTAIN)
        .values(
            status=STATUS_SUBMITTED,
            hubspot_ticket_id=ticket_id,
            submitted_at=_now(),
            reconciled_at=_now(),
            last_error_code=None,
            last_error=None,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.refresh(req)
    _audit(db, actor_id, "merchandise_request.ticket_linked", req, hubspot_ticket_id=ticket_id, note=note[:300])
    db.commit()
    return True
