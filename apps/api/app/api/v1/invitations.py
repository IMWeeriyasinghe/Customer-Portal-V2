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
from datetime import UTC, datetime
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import require_no_active_view_as, require_permission
from app.api.pagination import MAX_PAGE_SIZE, resolve_offset_page, set_offset_headers
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.invitation import (
    RESEND_GUARDED_STATUSES,
    STATUS_ENTRA_UNMATCHED,
    STATUS_READY_TO_SEND,
    STATUS_RETRIED,
    STATUS_REVOKED,
    STATUS_SEND_FAILED,
    STATUS_SUBMITTED,
    EntraDirectoryEntry,
    PortalInvitation,
)
from app.models.user import User
from app.services.audit import record_audit_event
from app.services.invitations import context_snapshot, list_candidates, resend_is_in_cooldown
from app.services.mail import (
    MailMessage,
    NotAllowlistedError,
    get_transport,
    render_invitation_email,
)
from app.services.provisioning import normalize_email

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
    """Returns (match_confidence, entra_object_id, external_state)."""
    user = db.query(User).filter(User.email_normalized == email_normalized).first()
    if user is not None and user.entra_object_id:
        row = (
            db.query(EntraDirectoryEntry)
            .filter(EntraDirectoryEntry.entra_object_id == user.entra_object_id)
            .first()
        )
        if row is not None:
            return "oid", row.entra_object_id, row.external_state
        return "oid", user.entra_object_id, ""
    row = (
        db.query(EntraDirectoryEntry)
        .filter(EntraDirectoryEntry.mail == email_normalized)
        .first()
    )
    if row is not None:
        return "email", row.entra_object_id, row.external_state
    return "none", "", ""


def _do_send(
    db: Session,
    inv: PortalInvitation,
    admin: User,
    settings: Settings,
    *,
    resend: bool,
) -> InvitationOut:
    """Shared single-send path: render, transport, status transition, audit."""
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

    subject, html_body, text_body = render_invitation_email(
        recipient_name=inv.email.split("@")[0],
        portal_url=portal_url,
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
            )
        )
    except NotAllowlistedError as exc:
        inv.status = STATUS_SEND_FAILED
        inv.last_error = str(exc)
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

    if result.status in ("submitted", "logged"):
        inv.status = STATUS_RETRIED if resend else STATUS_SUBMITTED
        inv.sent_at = datetime.now(UTC)
        inv.sent_by_user_id = admin.id
        inv.graph_message_id = result.provider_message_id
        inv.last_error = ""
        record_audit_event(
            db, actor_user_id=admin.id,
            action="invitation.resent" if resend else "invitation.sent",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"transport": transport.name, "result": result.status}, commit=False,
        )
    else:
        inv.status = STATUS_SEND_FAILED
        inv.last_error = result.detail[:1024]
        record_audit_event(
            db, actor_user_id=admin.id, action="invitation.send_failed",
            correlation_id=str(inv.id), target_type="portal_invitation", target_id=str(inv.id),
            details={"transport": transport.name, "detail": result.detail}, commit=False,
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
    return _do_send(db, inv, admin, settings, resend=False)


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
    return _do_send(db, inv, admin, settings, resend=True)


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
        return _do_send(db, inv, admin, settings, resend=True)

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
            out.append(_do_send(db, inv, admin, settings, resend=inv.status in RESEND_GUARDED_STATUSES))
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
        recipient_name=inv.email.split("@")[0],
        portal_url=portal_url,
    )
    try:
        ctx = json.loads(inv.intended_context or "{}")
    except ValueError:
        ctx = {}
    return InvitationPreviewOut(
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        recipient_email=inv.email,
        recipient_roles=list(ctx.get("roles", [])),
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


@router.get("/mail/health")
def mail_health(
    admin: User = Depends(_PERM),
    settings: Settings = Depends(get_settings),
) -> dict:
    return get_transport(settings).health()


@router.post("/entra-directory/refresh")
def refresh_entra_directory(
    admin: User = Depends(_PERM),
    db: Session = Depends(get_db),
    _v: None = Depends(require_no_active_view_as),
) -> dict:
    count = db.query(EntraDirectoryEntry).count()
    record_audit_event(
        db, actor_user_id=admin.id, action="invitation.directory_refreshed",
        correlation_id=uuid.uuid4().hex, target_type="entra_directory", target_id="",
        details={"rows": count, "note": "Graph sync not enabled (IT prerequisite pending)"},
    )
    return {
        "rows": count,
        "synced": False,
        "note": "Entra directory sync via Graph is not enabled in this build (IT prerequisite pending).",
    }
