"""
Portal Invitations admin API (2.3.0, architecture plan §8).

Every route requires ``portal_invitations.manage``; writes also require no
active View-As. The transport that actually sends is selected by
``MAIL_TRANSPORT`` - ``null`` (Dev default, sends nothing) or ``graph``
(inert until the IT prerequisites are met). A Graph 202 is recorded as
``submitted``, never ``delivered``.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import require_no_active_view_as, require_permission, require_portal_admin
from app.api.pagination import MAX_PAGE_SIZE, resolve_offset_page, set_offset_headers
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.invitation import (
    DELIVERY_BLOCKED,
    DELIVERY_DISABLED,
    DELIVERY_FAILED,
    DELIVERY_SENT,
    ENTRA_DIRECTORY_SYNC_STATE_ID,
    RESEND_GUARDED_STATUSES,
    STATUS_ENTRA_UNMATCHED,
    STATUS_READY_TO_SEND,
    STATUS_RETRIED,
    STATUS_REVOKED,
    STATUS_SEND_FAILED,
    STATUS_SUBMITTED,
    EntraDirectoryEntry,
    EntraDirectorySyncState,
    PortalInvitation,
)
from app.models.mail_allowlist import MailRecipientAllowlist
from app.models.mail_delivery_test import RESULT_BLOCKED, RESULT_FAILED, RESULT_SUBMITTED, MailDeliveryTest
from app.models.user import User
from app.services.audit import record_audit_event
from app.services.entra_directory import resolve_entra_match, sync_entra_directory
from app.services.invitation_policy import INTERNAL_DOMAIN as _INTERNAL_DOMAIN
from app.services.invitation_policy import (
    corporate_domain_required,
    effective_allowlist,
    evaluate_recipient,
    is_valid_email,
    normalize_recipient,
    parsed_domain,
)
from app.services.invitations import (
    context_snapshot,
    list_candidates,
    local_first_name_for,
    resend_is_in_cooldown,
)
from app.services.mail import (
    MailMessage,
    NotAllowlistedError,
    get_transport,
    render_delivery_test_email,
    render_invitation_email,
)
from app.services.mail.transport import invitation_logo_image, logo_data_uri
from app.services.mail_delivery_test import check_rate_limits, evaluate_delivery_test_recipient
from app.services.provisioning import normalize_email
from app.services.sync.lock import ENTRA_DIRECTORY_LOCK_ID, release_sync_lock, try_acquire_sync_lock

# A non-forced /send for an invitation delivered within this many seconds is
# treated as a duplicate submission and returns the existing outcome.
_SEND_INFLIGHT_LOCK_SECONDS = 10

router = APIRouter(prefix="/admin", tags=["admin", "invitations"])

_PERM = require_permission("portal_invitations.manage")


# --------------------------------------------------------------------------- #
# Schemas                                                                     #
# --------------------------------------------------------------------------- #
class InvitationCandidateOut(BaseModel):
    email: str
    display_name: str | None
    has_logged_in: bool
    roles: list[str]
    target_user_id: str | None
    entra_object_id: str | None
    entra_tenant_id: str | None
    entra_match: str
    entra_external_state: str | None
    invitation_state: str
    welcome_state: str
    first_login_state: str
    client_labels: list[str]


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    email_normalized: str
    status: str
    welcome_state: str
    match_confidence: str
    entra_object_id: str
    cohort: str
    correlation_id: str
    send_attempts: int
    sent_at: datetime | None
    last_attempt_at: datetime | None
    first_login_at: datetime | None
    last_error: str
    graph_message_id: str
    b2b_redeem_url: str
    # The authoritative delivery-lifecycle fields - never derive "was this
    # emailed?" from `status`/`sent_at` alone; see app/models/invitation.py.
    delivery_status: str
    delivery_reason: str
    created_at: datetime
    updated_at: datetime


class CreateInvitationRequest(BaseModel):
    email: str
    cohort: str = ""


class SendRequest(BaseModel):
    force: bool = False


class ReopenRequest(BaseModel):
    # Reopen a revoked invitation into a valid sendable state and (by default)
    # send it. ``force`` is accepted for symmetry with send/resend; the reopen
    # transition itself is unconditional once the row is confirmed revoked.
    send: bool = True
    force: bool = True


class BatchSendRequest(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list)
    cohort: str = ""
    force: bool = False


class InvitationPreviewOut(BaseModel):
    subject: str
    html_body: str
    text_body: str
    recipient_email: str
    recipient_roles: list[str]
    environment: str = ""
    is_non_production: bool = False


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #
def _out(inv: PortalInvitation) -> InvitationOut:
    return InvitationOut(
        id=inv.id,
        email=inv.email,
        email_normalized=inv.email_normalized,
        status=inv.status,
        welcome_state=inv.welcome_state,
        match_confidence=inv.match_confidence,
        entra_object_id=inv.entra_object_id,
        cohort=inv.cohort,
        correlation_id=inv.correlation_id,
        send_attempts=inv.send_attempts,
        sent_at=inv.sent_at,
        last_attempt_at=inv.last_attempt_at,
        first_login_at=inv.first_login_at,
        last_error=inv.last_error,
        graph_message_id=inv.graph_message_id,
        b2b_redeem_url=inv.b2b_redeem_url,
        delivery_status=inv.delivery_status,
        delivery_reason=inv.delivery_reason,
        created_at=inv.created_at,
        updated_at=inv.updated_at,
    )


def _is_valid_public_url(url: str) -> bool:
    """A configured PORTAL_PUBLIC_URL must be an absolute http(s) URL with a
    host. Anything else (empty, a bare hostname, a path) is a misconfiguration
    and the send path must refuse rather than email a wrong link."""
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _get(db: Session, invitation_id: uuid.UUID) -> PortalInvitation:
    inv = db.query(PortalInvitation).filter(PortalInvitation.id == invitation_id).first()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    return inv


def _match_confidence_for(db: Session, email_normalized: str) -> tuple[str, str, str]:
    """
    Returns (match_confidence, entra_object_id, external_state) for the
    PortalInvitation.match_confidence/entra_object_id columns - those only
    ever store "oid"/"email"/"none" (MATCH_CONFIDENCE), never "not_synced",
    so that state collapses to "none" here (a created/sent invitation
    predates any directory-refresh nuance; the live "Entra match" column
    the admin screen shows uses resolve_entra_match's full "not_synced"
    distinction directly - see list_candidates).
    """
    user = db.query(User).filter(User.email_normalized == email_normalized).first()
    result = resolve_entra_match(db, user=user, email_normalized=email_normalized)
    status = "none" if result.status == "not_synced" else result.status
    return status, result.entra_object_id, result.external_state


def _do_send(
    db: Session,
    inv: PortalInvitation,
    admin: User,
    settings: Settings,
    *,
    resend: bool,
    force: bool = False,
) -> InvitationOut:
    """Shared single-send path: double-submit guard, policy check, render,
    transport, status transition, audit."""
    # --- Idempotency / double-submit guard (Task: concurrency) ------------- #
    # A non-forced send whose invitation was already delivered moments ago is
    # a duplicate submission (rapid double-click, or two concurrent requests
    # that both passed the route guard): return the existing outcome instead
    # of sending a second email. A forced send / resend / reopen is a
    # deliberate re-send and always proceeds.
    if not force:
        db.refresh(inv)
        if inv.sent_at is not None and inv.status in (STATUS_SUBMITTED, STATUS_RETRIED):
            sent_at = inv.sent_at if inv.sent_at.tzinfo else inv.sent_at.replace(tzinfo=UTC)
            if (datetime.now(UTC) - sent_at) < timedelta(seconds=_SEND_INFLIGHT_LOCK_SECONDS):
                return _out(inv)

    portal_url = (settings.portal_public_url or "").strip()
    if not _is_valid_public_url(portal_url):
        # Fail closed: never send an invitation with a missing / malformed
        # portal link. Persist the outcome + its audit row before raising.
        inv.send_attempts += 1
        inv.last_attempt_at = datetime.now(UTC)
        inv.status = STATUS_SEND_FAILED
        inv.last_error = (
            "PORTAL_PUBLIC_URL is not configured with a valid absolute http(s) URL; "
            "refusing to send an invitation with a wrong link."
        )
        inv.delivery_status = DELIVERY_FAILED
        inv.delivery_reason = "The portal link is not configured; the invitation was not sent."
        record_audit_event(
            db, actor_user_id=admin.id, action="invitation.send_failed",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"reason": "portal_url_unconfigured"}, commit=False,
        )
        db.commit()
        db.refresh(inv)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The portal public URL is not configured; the invitation was not sent.",
        )

    # --- Central invitation-delivery policy (the one gate) ----------------- #
    # The Graph mail service is never reached unless this returns allowed.
    decision = evaluate_recipient(
        db, recipient_email=inv.email, settings=settings, invitation_is_eligible=True
    )
    if not decision.allowed:
        inv.send_attempts += 1
        inv.last_attempt_at = datetime.now(UTC)
        inv.status = STATUS_SEND_FAILED
        inv.last_error = decision.user_message
        inv.delivery_status = DELIVERY_BLOCKED
        inv.delivery_reason = decision.user_message
        record_audit_event(
            db, actor_user_id=admin.id, action="invitation.blocked_by_policy",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={
                "rejection_code": decision.rejection_code,
                "environment": decision.environment,
                "policy": decision.policy,
                "recipient_scope": decision.recipient_scope,
                "resend": resend,
            },
            commit=False,
        )
        db.commit()
        db.refresh(inv)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=decision.user_message
        )

    subject, html_body, text_body = render_invitation_email(
        recipient_email=inv.email,
        first_name=local_first_name_for(db, inv.email),
        portal_url=portal_url,
        environment=settings.environment,
    )
    transport = get_transport(settings)
    inv.send_attempts += 1
    inv.last_attempt_at = datetime.now(UTC)
    try:
        result = transport.send(
            MailMessage(
                to=inv.email,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                correlation_id=str(inv.id),
                from_name=settings.mail_from_name,
                policy_approved=True,
                inline_images=(invitation_logo_image(),),
            )
        )
    except NotAllowlistedError as exc:
        inv.status = STATUS_SEND_FAILED
        inv.last_error = str(exc)
        inv.delivery_status = DELIVERY_BLOCKED
        inv.delivery_reason = str(exc)
        record_audit_event(
            db, actor_user_id=admin.id, action="invitation.send_failed",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"reason": "not_allowlisted", "transport": transport.name}, commit=False,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        # Any other transport error must still persist send_failed + its audit
        # before this call returns/raises, so the outcome is durable.
        inv.status = STATUS_SEND_FAILED
        inv.last_error = f"{type(exc).__name__}: {exc}"[:1024]
        inv.delivery_status = DELIVERY_FAILED
        inv.delivery_reason = "The mail transport raised an unexpected error."
        record_audit_event(
            db, actor_user_id=admin.id, action="invitation.send_failed",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"reason": "transport_exception", "transport": getattr(transport, "name", "?")},
            commit=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The mail transport raised an error; the invitation is marked send_failed.",
        ) from exc

    _audit_ctx = {
        "environment": settings.environment,
        "policy": decision.policy,
        "recipient_scope": decision.recipient_scope,
    }
    if result.status in ("submitted", "logged"):
        # `status` (the invitation record) advances the same way regardless of
        # transport - an attempt was recorded and accepted by the selected
        # transport. `delivery_status` is what must never lie: only a real
        # Graph 202 ("submitted") is ever "sent"; the null transport's
        # "logged" result means no email left the building, full stop.
        inv.status = STATUS_RETRIED if resend else STATUS_SUBMITTED
        inv.sent_at = datetime.now(UTC)
        inv.sent_by_user_id = admin.id
        inv.graph_message_id = result.provider_message_id
        inv.last_error = ""
        if result.status == "submitted":
            inv.delivery_status = DELIVERY_SENT
            inv.delivery_reason = ""
        else:  # "logged" - the null (no-send) transport
            inv.delivery_status = DELIVERY_DISABLED
            inv.delivery_reason = (
                "Email delivery is disabled in this environment (no-send transport); "
                "no email was sent. The attempt was recorded only."
            )
        record_audit_event(
            db, actor_user_id=admin.id,
            action="invitation.resent" if resend else "invitation.sent",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"transport": transport.name, "result": result.status, **_audit_ctx},
            commit=False,
        )
    else:
        inv.status = STATUS_SEND_FAILED
        inv.last_error = result.detail[:1024]
        inv.delivery_status = DELIVERY_FAILED
        inv.delivery_reason = result.detail[:500]
        record_audit_event(
            db, actor_user_id=admin.id, action="invitation.send_failed",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"transport": transport.name, "detail": result.detail, **_audit_ctx},
            commit=False,
        )
    db.commit()
    db.refresh(inv)
    return _out(inv)


# --------------------------------------------------------------------------- #
# Routes                                                                      #
# --------------------------------------------------------------------------- #
@router.get("/invitation-candidates", response_model=list[InvitationCandidateOut])
def get_invitation_candidates(
    q: str = Query(default="", max_length=320),
    identity_type: str | None = Query(default=None),
    invitation_state: str | None = Query(default=None),
    first_login_state: str | None = Query(default=None),
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
) -> list[InvitationCandidateOut]:
    rows = list_candidates(
        db,
        q=q,
        identity_type=identity_type,
        invitation_state=invitation_state,
        first_login_state=first_login_state,
    )
    return [InvitationCandidateOut(**vars(r)) for r in rows]


_INVITATION_SORT = {
    "email": PortalInvitation.email,
    "status": PortalInvitation.status,
    "cohort": PortalInvitation.cohort,
    "sent_at": PortalInvitation.sent_at,
    "created_at": PortalInvitation.created_at,
}


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(
    response: Response,
    q: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    cohort: str | None = Query(default=None),
    sort: str | None = Query(default=None),
    dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
) -> list[InvitationOut]:
    query = db.query(PortalInvitation)
    if q:
        query = query.filter(PortalInvitation.email.ilike(f"%{q.strip()}%"))
    if status_filter:
        query = query.filter(PortalInvitation.status == status_filter)
    if cohort:
        query = query.filter(PortalInvitation.cohort == cohort)
    col = _INVITATION_SORT.get(sort or "")
    if col is not None:
        query = query.order_by(col.desc() if dir == "desc" else col.asc(), PortalInvitation.id)
    else:
        query = query.order_by(PortalInvitation.created_at.desc(), PortalInvitation.id)
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        rows = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        rows = query.limit(1000).all()
    return [_out(r) for r in rows]


@router.get("/invitations/{invitation_id}", response_model=InvitationOut)
def get_invitation(
    invitation_id: uuid.UUID,
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
) -> InvitationOut:
    """Single-row read - used by the console to re-sync one invitation after a
    409 (another administrator may already have changed it)."""
    return _out(_get(db, invitation_id))


@router.post("/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: CreateInvitationRequest,
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> InvitationOut:
    email_n = normalize_email(payload.email)
    if not email_n or "@" not in email_n:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A valid email is required")

    match, oid, _ext = _match_confidence_for(db, email_n)
    existing = (
        db.query(PortalInvitation).filter(PortalInvitation.email_normalized == email_n).first()
    )
    new_status = STATUS_READY_TO_SEND if match != "none" else STATUS_ENTRA_UNMATCHED
    snapshot = json.dumps(context_snapshot(db, email_n))

    if existing is not None:
        # One live record per email - refresh it in place (a resend flow).
        existing.email = payload.email
        existing.cohort = payload.cohort or existing.cohort
        existing.match_confidence = match
        existing.entra_object_id = oid
        existing.intended_context = snapshot
        if existing.status in (STATUS_REVOKED, "", "not_sent", STATUS_ENTRA_UNMATCHED):
            existing.status = new_status
        inv = existing
    else:
        inv = PortalInvitation(
            email=payload.email,
            email_normalized=email_n,
            cohort=payload.cohort,
            match_confidence=match,
            entra_object_id=oid,
            intended_context=snapshot,
            status=new_status,
            correlation_id=uuid.uuid4().hex,
        )
        db.add(inv)
    db.flush()
    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.created",
        correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
        details={"match_confidence": match, "status": inv.status}, commit=False,
    )
    db.commit()
    db.refresh(inv)
    return _out(inv)


@router.post("/invitations/{invitation_id}/send", response_model=InvitationOut)
def send_invitation(
    invitation_id: uuid.UUID,
    payload: SendRequest = Body(default=SendRequest()),
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> InvitationOut:
    inv = _get(db, invitation_id)
    if inv.status == STATUS_REVOKED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation is revoked")
    if inv.status in RESEND_GUARDED_STATUSES and not payload.force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Already {inv.status}; pass force=true to send again.",
        )
    return _do_send(db, inv, admin, settings, resend=False, force=payload.force)


@router.post("/invitations/{invitation_id}/resend", response_model=InvitationOut)
def resend_invitation(
    invitation_id: uuid.UUID,
    payload: SendRequest = Body(default=SendRequest()),
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> InvitationOut:
    inv = _get(db, invitation_id)
    if inv.status == STATUS_REVOKED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation is revoked")
    if resend_is_in_cooldown(inv, settings) and not payload.force:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Within the resend cooldown; a Portal Administrator can pass force=true.",
        )
    return _do_send(db, inv, admin, settings, resend=True, force=payload.force)


@router.post("/invitations/{invitation_id}/reopen", response_model=InvitationOut)
def reopen_invitation(
    invitation_id: uuid.UUID,
    payload: ReopenRequest = Body(default=ReopenRequest()),
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> InvitationOut:
    """
    Reopen a **revoked** invitation into a valid sendable state and, by default,
    send it. Distinct from ``send`` / ``resend`` (which correctly 409 on a
    revoked row): this is the only path that transitions ``revoked`` back.

    Transaction A (the reopen) is an atomic compare-and-set - one guarded UPDATE
    (``WHERE id = :id AND status = 'revoked'``). Only the request whose UPDATE
    matches proceeds, so under two simultaneous reopens exactly one wins and
    exactly one ``invitation.reopened`` audit event is written. It is committed
    on its own, so a later send failure can neither roll it back nor omit its
    audit row. The prior ``invitation.revoked`` history is untouched.
    """
    inv = _get(db, invitation_id)  # 404 if unknown

    # Read-only prep for the CAS.
    match, oid, _ext = _match_confidence_for(db, inv.email_normalized)
    snapshot = json.dumps(context_snapshot(db, inv.email_normalized))
    new_status = STATUS_READY_TO_SEND if match != "none" else STATUS_ENTRA_UNMATCHED

    # Transaction A - atomic compare-and-set.
    changed = (
        db.query(PortalInvitation)
        .filter(PortalInvitation.id == invitation_id, PortalInvitation.status == STATUS_REVOKED)
        .update(
            {
                "status": new_status,
                "match_confidence": match,
                "entra_object_id": oid,
                "intended_context": snapshot,
            },
            synchronize_session=False,
        )
    )
    if changed != 1:
        db.rollback()
        current = _get(db, invitation_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invitation is not revoked (currently {current.status})",
        )

    db.expire(inv)
    inv = _get(db, invitation_id)
    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.reopened",
        correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
        details={"previous_status": STATUS_REVOKED, "new_status": new_status}, commit=False,
    )
    db.commit()  # the reopen + its single invitation.reopened audit are now durable
    db.refresh(inv)

    if payload.send and inv.status == STATUS_READY_TO_SEND:
        # Reopen-and-resend is an explicit, deliberate re-send.
        return _do_send(db, inv, admin, settings, resend=True, force=True)

    # entra_unmatched (or send=False): the honest state, never reported as "resent".
    return _out(inv)


@router.post("/invitations/send-batch", response_model=list[InvitationOut])
def send_batch(
    payload: BatchSendRequest,
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> list[InvitationOut]:
    query = db.query(PortalInvitation)
    if payload.ids:
        query = query.filter(PortalInvitation.id.in_(payload.ids))
    elif payload.cohort:
        query = query.filter(PortalInvitation.cohort == payload.cohort)
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide ids or a cohort")
    rows = query.all()
    if len(rows) > settings.invitation_send_batch_max:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch of {len(rows)} exceeds the cap of {settings.invitation_send_batch_max}.",
        )
    out: list[InvitationOut] = []
    for inv in rows:
        if inv.status == STATUS_REVOKED:
            continue
        if inv.status in RESEND_GUARDED_STATUSES and not payload.force:
            out.append(_out(inv))
            continue
        try:
            out.append(
                _do_send(
                    db, inv, admin, settings,
                    resend=inv.status in RESEND_GUARDED_STATUSES, force=payload.force,
                )
            )
        except HTTPException:
            db.rollback()
            db.refresh(inv)
            out.append(_out(inv))
    return out


@router.post("/invitations/{invitation_id}/revoke", response_model=InvitationOut)
def revoke_invitation(
    invitation_id: uuid.UUID,
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    _v: None = Depends(require_no_active_view_as),
) -> InvitationOut:
    inv = _get(db, invitation_id)
    inv.status = STATUS_REVOKED
    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.revoked",
        correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
        commit=False,
    )
    db.commit()
    db.refresh(inv)
    return _out(inv)


@router.get("/invitations/{invitation_id}/preview", response_model=InvitationPreviewOut)
def preview_invitation(
    invitation_id: uuid.UUID,
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvitationPreviewOut:
    inv = _get(db, invitation_id)
    portal_url = (settings.portal_public_url or "").strip()
    if not _is_valid_public_url(portal_url):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "The portal public URL (PORTAL_PUBLIC_URL) is not configured; "
                "the invitation preview cannot be rendered."
            ),
        )
    subject, html_body, text_body = render_invitation_email(
        recipient_email=inv.email,
        first_name=local_first_name_for(db, inv.email),
        portal_url=portal_url,
        environment=settings.environment,
        logo_src=logo_data_uri(),  # inline data: URI so the logo shows in the browser preview
    )
    try:
        ctx = json.loads(inv.intended_context or "{}")
    except ValueError:
        ctx = {}
    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.previewed",
        correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
        details={"environment": settings.environment},
    )
    non_prod = settings.environment.strip().lower() in ("dev", "azure-dev", "uat")
    return InvitationPreviewOut(
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        recipient_email=inv.email,
        recipient_roles=list(ctx.get("roles", [])),
        environment=settings.environment,
        is_non_production=non_prod,
    )


@router.post("/invitations/{invitation_id}/entra-b2b-invite", response_model=InvitationOut)
def entra_b2b_invite(
    invitation_id: uuid.UUID,
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    _v: None = Depends(require_no_active_view_as),
) -> InvitationOut:
    inv = _get(db, invitation_id)
    row = (
        db.query(EntraDirectoryEntry)
        .filter(EntraDirectoryEntry.mail == inv.email_normalized)
        .first()
    )
    if row is not None and row.external_state == "Accepted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This external identity has already accepted a B2B invitation.",
        )
    # The live Graph POST /invitations (sendInvitationMessage=false) is not
    # wired in this build - it needs the User.Invite.All app permission +
    # admin consent (an IT prerequisite). Record the intent for the audit
    # trail; the row stays where it is.
    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.entra_b2b_invited",
        correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
        details={"note": "graph B2B invite not enabled (IT prerequisite pending)"}, commit=False,
    )
    db.commit()
    db.refresh(inv)
    return _out(inv)


def _env_prefix(environment: str) -> str:
    e = (environment or "").strip().lower()
    if e in ("dev", "azure-dev"):
        return "Development"
    if e == "uat":
        return "UAT"
    if e == "prod":
        return "Production"
    return environment or "This environment"


def delivery_state_label(*, environment: str, transport_name: str, policy: str) -> tuple[bool, str]:
    """Derives the human-facing "is delivery actually enabled?" state from
    BOTH the transport and the policy together - never from policy alone,
    which is how the Production banner used to read "Live client delivery
    enabled" even while MAIL_TRANSPORT=null made that false."""
    prefix = _env_prefix(environment)
    sends = transport_name == "graph"
    p = (policy or "").strip().lower()
    if p not in ("internal_allowlist", "production"):
        return False, f"{prefix} — email delivery is not configured"
    if p == "production":
        if sends:
            return True, f"{prefix} — Live client delivery enabled"
        return False, f"{prefix} configured, but email delivery disabled"
    # internal_allowlist
    if sends:
        return True, f"{prefix} — Internal test delivery enabled"
    return False, f"{prefix} — Internal test delivery disabled"


@router.get("/mail/health")
def mail_health(
    admin: User = Depends(_PERM),
    settings: Settings = Depends(get_settings),
) -> dict:
    health = get_transport(settings).health()
    delivery_enabled, delivery_label = delivery_state_label(
        environment=settings.environment,
        transport_name=health.get("transport", ""),
        policy=health.get("invitation_policy", ""),
    )
    health["delivery_enabled"] = delivery_enabled
    health["delivery_label"] = delivery_label
    return health


# --------------------------------------------------------------------------- #
# Invitation Delivery Controls - environment indicator + portal-managed       #
# recipient allowlist. Management is restricted to full Portal Administrators  #
# and blocked during a View-As session. Nothing here ever sends an email.     #
# --------------------------------------------------------------------------- #
class MailAllowlistEntryOut(BaseModel):
    id: str | None
    normalized_email: str
    enabled: bool
    note: str
    source: str  # "environment" | "portal_managed"
    updated_at: datetime | None = None
    updated_by: str | None = None


class DeliveryControlsOut(BaseModel):
    environment: str
    environment_label: str
    policy: str
    is_production: bool
    is_non_production: bool
    corporate_domain_required: bool
    internal_domain: str
    entries: list[MailAllowlistEntryOut]
    # Derived from transport + policy together - see delivery_state_label().
    delivery_enabled: bool
    delivery_label: str


class MailAllowlistCreate(BaseModel):
    email: str
    note: str = ""


class MailAllowlistUpdate(BaseModel):
    enabled: bool | None = None
    note: str | None = None


def _delivery_controls(db: Session, settings: Settings) -> DeliveryControlsOut:
    env = settings.environment
    transport_name = get_transport(settings).name
    policy = (settings.mail_invitation_policy or "").strip().lower() or "(unset)"
    delivery_enabled, delivery_label = delivery_state_label(
        environment=env, transport_name=transport_name, policy=policy
    )
    return DeliveryControlsOut(
        environment=env,
        environment_label=delivery_label,
        policy=policy,
        is_production=env.strip().lower() == "prod",
        is_non_production=env.strip().lower() in ("dev", "azure-dev", "uat", "test"),
        corporate_domain_required=corporate_domain_required(settings),
        internal_domain=_INTERNAL_DOMAIN,
        entries=[MailAllowlistEntryOut(**e) for e in effective_allowlist(db, settings)],
        delivery_enabled=delivery_enabled,
        delivery_label=delivery_label,
    )


@router.get("/invitation-delivery-controls", response_model=DeliveryControlsOut)
def get_delivery_controls(
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DeliveryControlsOut:
    return _delivery_controls(db, settings)


def _validate_new_allowlist_email(raw: str, settings: Settings) -> str:
    normalized = normalize_recipient(raw)
    if not is_valid_email(normalized):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Enter a valid email address.",
        )
    if "+" in normalized.rsplit("@", 1)[0]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Plus-addressed (name+tag@) addresses are not accepted.",
        )
    # UAT (and any corporate-only environment) only accepts Dijital Team
    # addresses; Dev keeps the explicitly-approved test-recipient exception.
    if corporate_domain_required(settings) and parsed_domain(normalized) != _INTERNAL_DOMAIN:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"This environment only accepts @{_INTERNAL_DOMAIN} addresses.",
        )
    return normalized


@router.post(
    "/mail-allowlist",
    response_model=MailAllowlistEntryOut,
    status_code=status.HTTP_201_CREATED,
)
def add_mail_allowlist_entry(
    payload: MailAllowlistCreate,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> MailAllowlistEntryOut:
    normalized = _validate_new_allowlist_email(payload.email, settings)
    if (
        db.query(MailRecipientAllowlist)
        .filter(MailRecipientAllowlist.normalized_email == normalized)
        .first()
        is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That email address is already on the Mail Allowlist.",
        )
    row = MailRecipientAllowlist(
        normalized_email=normalized,
        enabled=True,
        note=(payload.note or "").strip()[:500],
        created_by=admin.id,
        updated_by=admin.id,
    )
    db.add(row)
    db.flush()
    record_audit_event(
        db, actor_user_id=admin.id, action="mail_allowlist.added",
        correlation_id=str(row.id), target_type="mail_recipient_allowlist", target_id=str(row.id),
        details={"note": row.note}, commit=False,
    )
    db.commit()
    db.refresh(row)
    return MailAllowlistEntryOut(
        id=str(row.id), normalized_email=row.normalized_email, enabled=row.enabled,
        note=row.note, source="portal_managed", updated_at=row.updated_at,
        updated_by=str(row.updated_by) if row.updated_by else None,
    )


def _get_allowlist_row(db: Session, entry_id: uuid.UUID) -> MailRecipientAllowlist:
    row = (
        db.query(MailRecipientAllowlist)
        .filter(MailRecipientAllowlist.id == entry_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Allowlist entry not found")
    return row


@router.patch("/mail-allowlist/{entry_id}", response_model=MailAllowlistEntryOut)
def update_mail_allowlist_entry(
    entry_id: uuid.UUID,
    payload: MailAllowlistUpdate,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
    _v: None = Depends(require_no_active_view_as),
) -> MailAllowlistEntryOut:
    row = _get_allowlist_row(db, entry_id)
    changed_enabled = payload.enabled is not None and payload.enabled != row.enabled
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.note is not None:
        row.note = payload.note.strip()[:500]
    row.updated_by = admin.id
    if changed_enabled:
        record_audit_event(
            db, actor_user_id=admin.id,
            action="mail_allowlist.enabled" if row.enabled else "mail_allowlist.disabled",
            correlation_id=str(row.id), target_type="mail_recipient_allowlist", target_id=str(row.id),
            details={}, commit=False,
        )
    db.commit()
    db.refresh(row)
    return MailAllowlistEntryOut(
        id=str(row.id), normalized_email=row.normalized_email, enabled=row.enabled,
        note=row.note, source="portal_managed", updated_at=row.updated_at,
        updated_by=str(row.updated_by) if row.updated_by else None,
    )


@router.delete("/mail-allowlist/{entry_id}", status_code=status.HTTP_200_OK)
def delete_mail_allowlist_entry(
    entry_id: uuid.UUID,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
    _v: None = Depends(require_no_active_view_as),
) -> dict:
    row = _get_allowlist_row(db, entry_id)
    email = row.normalized_email
    record_audit_event(
        db, actor_user_id=admin.id, action="mail_allowlist.removed",
        correlation_id=str(row.id), target_type="mail_recipient_allowlist", target_id=str(row.id),
        details={"normalized_email": email}, commit=False,
    )
    db.delete(row)
    db.commit()
    return {"deleted": True, "normalized_email": email}


@router.get("/entra-directory/status")
def get_entra_directory_status(
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
) -> dict:
    """
    Read-only sync status (2.13.2) so the admin UI can show "Last
    refreshed: ..." next to the Refresh directory button without
    triggering a sync - lets an admin judge data freshness before
    deciding whether to click it. Never acquires the sync lock (a GET
    must never block/compete with an in-flight refresh).
    """
    state = db.get(EntraDirectorySyncState, ENTRA_DIRECTORY_SYNC_STATE_ID)
    if state is None:
        return {"last_success_at": None, "last_attempted_at": None, "last_error": ""}
    return {
        "last_success_at": state.last_success_at,
        "last_attempted_at": state.last_attempted_at,
        "last_error": state.last_error,
    }


@router.post("/entra-directory/refresh")
def refresh_entra_directory(
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    _v: None = Depends(require_no_active_view_as),
) -> dict:
    """
    Real Microsoft Graph directory sync (2.13.0) - auth via the API's
    managed identity (DefaultAzureCredential, same pattern as
    GraphMailTransport), requesting the Graph application permission
    User.Read.All. Never exposes a token or raw Graph error text beyond
    what sync_entra_directory already sanitizes (it never logs the token
    at all - see app/integrations/graph/directory_client.py).

    Guarded by the same named-lock mechanism as the BambooHR sync (just a
    second row in the same sync_locks table) so a scheduled tick and a
    manual click can never run concurrently.
    """
    entra_token = try_acquire_sync_lock(db, holder=f"manual:{admin.id}", lock_id=ENTRA_DIRECTORY_LOCK_ID)
    if not entra_token:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An Entra directory sync is already running.",
        )
    try:
        result = sync_entra_directory(db)
    finally:
        release_sync_lock(db, lock_id=ENTRA_DIRECTORY_LOCK_ID, token=entra_token)

    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.directory_refreshed",
        correlation_id=uuid.uuid4().hex, target_type="entra_directory", target_id="",
        details={
            "synced": result.synced,
            "users_retrieved": result.users_retrieved,
            "created": result.created,
            "updated": result.updated,
            "removed": result.removed,
            "unchanged": result.unchanged,
            "error": result.error,
        },
    )
    return {
        "synced": result.synced,
        "users_retrieved": result.users_retrieved,
        "created": result.created,
        "updated": result.updated,
        "removed": result.removed,
        "unchanged": result.unchanged,
        "error": result.error,
        "permission_denied": result.permission_denied,
    }


# --------------------------------------------------------------------------- #
# Mail delivery test (2.3.1) - a Portal Administrator-only diagnostic,       #
# deliberately gated by its own permission (portal_invitations.test_delivery) #
# and its own policy (evaluate_delivery_test_recipient), never the ordinary   #
# invitation eligibility pipeline. Sending one never creates an Entra guest,  #
# an Eligible Recipients row, or a portal invitation.                        #
# --------------------------------------------------------------------------- #
_PERM_TEST_DELIVERY = require_permission("portal_invitations.test_delivery")


class DeliveryTestConfigOut(BaseModel):
    enabled: bool
    environment: str
    policy: str
    transport: str
    sender_address: str
    sender_name: str
    requires_confirmation: bool  # true for admin_any_recipient (Production)


class DeliveryTestSendRequest(BaseModel):
    email: str = Field(min_length=1, max_length=320)


class DeliveryTestOut(BaseModel):
    id: str
    correlation_id: str
    recipient_normalized: str
    recipient_scope: str
    environment: str
    policy: str
    transport: str
    result: str
    failure_reason: str
    http_status: int | None
    requested_at: datetime
    requested_by_user_id: str


def _delivery_test_out(row: MailDeliveryTest) -> DeliveryTestOut:
    return DeliveryTestOut(
        id=str(row.id),
        correlation_id=row.correlation_id,
        recipient_normalized=row.recipient_normalized,
        recipient_scope=row.recipient_scope,
        environment=row.environment,
        policy=row.policy,
        transport=row.transport,
        result=row.result,
        failure_reason=row.failure_reason,
        http_status=row.http_status,
        requested_at=row.created_at,
        requested_by_user_id=str(row.requested_by_user_id),
    )


@router.get("/mail/delivery-test/config", response_model=DeliveryTestConfigOut)
def get_delivery_test_config(
    admin: User = Depends(_PERM_TEST_DELIVERY),
    settings: Settings = Depends(get_settings),
) -> DeliveryTestConfigOut:
    policy = (settings.mail_delivery_test_policy or "").strip().lower()
    return DeliveryTestConfigOut(
        enabled=settings.mail_delivery_test_enabled,
        environment=settings.environment,
        policy=policy or "(unset)",
        transport=settings.mail_transport,
        sender_address=settings.mail_shared_mailbox,
        sender_name=settings.mail_from_name,
        requires_confirmation=policy == "admin_any_recipient",
    )


@router.get("/mail/delivery-test/history", response_model=list[DeliveryTestOut])
def get_delivery_test_history(
    admin: User = Depends(_PERM_TEST_DELIVERY),
    db: Session = Depends(get_db),
) -> list[DeliveryTestOut]:
    rows = (
        db.query(MailDeliveryTest)
        .order_by(MailDeliveryTest.created_at.desc())
        .limit(50)
        .all()
    )
    return [_delivery_test_out(r) for r in rows]


@router.post("/mail/delivery-test/send", response_model=DeliveryTestOut)
def send_delivery_test(
    payload: DeliveryTestSendRequest,
    admin: User = Depends(_PERM_TEST_DELIVERY),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _v: None = Depends(require_no_active_view_as),
) -> DeliveryTestOut:
    correlation_id = uuid.uuid4().hex

    decision = evaluate_delivery_test_recipient(db, recipient_email=payload.email, settings=settings)
    if not decision.allowed:
        record_audit_event(
            db, actor_user_id=admin.id, action="mail.delivery_test.requested",
            correlation_id=correlation_id, target_type="mail_delivery_test", target_id="",
            details={
                "rejection_code": decision.rejection_code, "environment": decision.environment,
                "policy": decision.policy, "recipient_scope": decision.recipient_scope,
            },
            commit=False,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=decision.user_message)

    rate = check_rate_limits(db, actor_user_id=admin.id, settings=settings)
    if not rate.allowed:
        record_audit_event(
            db, actor_user_id=admin.id, action="mail.delivery_test.requested",
            correlation_id=correlation_id, target_type="mail_delivery_test", target_id="",
            details={"rejection_code": rate.rejection_code, "environment": decision.environment},
            commit=False,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=rate.user_message)

    record_audit_event(
        db, actor_user_id=admin.id, action="mail.delivery_test.requested",
        correlation_id=correlation_id, target_type="mail_delivery_test", target_id="",
        details={
            "environment": decision.environment, "policy": decision.policy,
            "recipient_scope": decision.recipient_scope,
        },
        commit=False,
    )
    db.commit()

    sent_at_utc = datetime.now(UTC).isoformat()
    subject, html_body, text_body = render_delivery_test_email(
        environment=settings.environment, correlation_id=correlation_id, sent_at_utc=sent_at_utc,
    )
    transport = get_transport(settings)
    try:
        result = transport.send(
            MailMessage(
                to=decision.normalized_recipient,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                correlation_id=correlation_id,
                from_name=settings.mail_from_name,
                policy_approved=True,
                inline_images=(invitation_logo_image(),),
            )
        )
    except NotAllowlistedError as exc:
        row = MailDeliveryTest(
            requested_by_user_id=admin.id, recipient_normalized=decision.normalized_recipient,
            recipient_scope=decision.recipient_scope, environment=decision.environment,
            policy=decision.policy, transport=transport.name, correlation_id=correlation_id,
            result=RESULT_BLOCKED, failure_reason=str(exc)[:500],
        )
        db.add(row)
        record_audit_event(
            db, actor_user_id=admin.id, action="mail.delivery_test.failed",
            correlation_id=correlation_id, target_type="mail_delivery_test", target_id="",
            details={"reason": "not_allowlisted", "transport": transport.name}, commit=False,
        )
        db.commit()
        db.refresh(row)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:  # transport error must still persist a durable outcome
        row = MailDeliveryTest(
            requested_by_user_id=admin.id, recipient_normalized=decision.normalized_recipient,
            recipient_scope=decision.recipient_scope, environment=decision.environment,
            policy=decision.policy, transport=getattr(transport, "name", "?"), correlation_id=correlation_id,
            result=RESULT_FAILED, failure_reason=f"{type(exc).__name__}: {exc}"[:500],
        )
        db.add(row)
        record_audit_event(
            db, actor_user_id=admin.id, action="mail.delivery_test.failed",
            correlation_id=correlation_id, target_type="mail_delivery_test", target_id="",
            details={"reason": "transport_exception", "transport": getattr(transport, "name", "?")}, commit=False,
        )
        db.commit()
        db.refresh(row)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The mail transport raised an error; the delivery test is marked failed.",
        ) from exc

    if result.status in ("submitted", "logged"):
        # Only a real Graph submission is ever "submitted" - the null
        # transport's "logged" result is recorded as failed here (unlike an
        # invitation's "disabled" delivery_status): a delivery *test*'s
        # whole purpose is to prove the transport actually sends, so a
        # no-send transport did not satisfy that purpose.
        outcome = RESULT_SUBMITTED if result.status == "submitted" else RESULT_FAILED
        failure_reason = "" if result.status == "submitted" else (
            "Email delivery is disabled in this environment (no-send transport); "
            "no email was sent, so the delivery test did not run."
        )
        action = "mail.delivery_test.submitted" if outcome == RESULT_SUBMITTED else "mail.delivery_test.failed"
    else:
        outcome = RESULT_FAILED
        failure_reason = result.detail[:500]
        action = "mail.delivery_test.failed"

    row = MailDeliveryTest(
        requested_by_user_id=admin.id, recipient_normalized=decision.normalized_recipient,
        recipient_scope=decision.recipient_scope, environment=decision.environment,
        policy=decision.policy, transport=transport.name, correlation_id=correlation_id,
        result=outcome, failure_reason=failure_reason,
        http_status=(result.extra or {}).get("http_status") if result.extra else None,
    )
    db.add(row)
    record_audit_event(
        db, actor_user_id=admin.id, action=action,
        correlation_id=correlation_id, target_type="mail_delivery_test", target_id="",
        details={
            "transport": transport.name, "result": result.status, "environment": decision.environment,
            "policy": decision.policy, "recipient_scope": decision.recipient_scope,
        },
        commit=False,
    )
    db.commit()
    db.refresh(row)
    return _delivery_test_out(row)
