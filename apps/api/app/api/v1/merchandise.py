"""
Client Services - Merchandise Requests (v2.17.0).

Customer endpoints act strictly as the REAL signed-in user:
- get_current_user (never the View-As effective identity) and
  require_no_active_view_as - an administrator previewing a customer can never
  raise a ticket in that customer's name;
- eligibility from the actor's own ACTIVE Client User / Client Manager
  relationships (app/services/client_services.py) - a client_id outside them
  is a 404, indistinguishable from an unknown client.

The lifecycle (idempotency, atomic claims, ambiguous-outcome handling) lives in
app/services/merchandise.py; HubSpot access in app/integrations/hubspot/.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_active_view_as_session,
    get_client_service_permissions,
    get_current_user,
    get_scope,
    require_no_active_view_as,
    require_permission,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.integrations.hubspot.client import TicketTransport, get_ticket_transport
from app.models.client import Client
from app.models.merchandise_request import (
    MERCHANDISE_STATUSES,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RECORDED_ONLY,
    STATUS_SUBMITTED,
    STATUS_UNCERTAIN,
    MerchandiseRequest,
)
from app.models.rbac import PERM_MERCHANDISE_REQUESTS_VIEW
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.schemas.merchandise import (
    AdminLinkTicketIn,
    AdminMerchandiseRequestOut,
    AdminMerchandiseRequestPage,
    AdminResolveIn,
    MerchandiseCatalogueOut,
    MerchandiseClientOut,
    MerchandiseItemOut,
    MerchandiseRequestIn,
    MerchandiseRequestOut,
)
from app.services.client_services import merchandise_eligible_client_ids
from app.services.merchandise import (
    MerchandiseConflict,
    admin_link_ticket,
    admin_release_for_retry,
    reconcile,
    requests_in_last_hour,
    submit_request,
)
from app.services.merchandise_catalogue import (
    CATEGORY_DETAIL_FIELDS,
    CUSTOM_DESCRIPTION_MIN_LENGTH,
    CUSTOM_ITEM_KEY,
    MERCHANDISE_CATALOGUE,
    available_items,
    item_by_key,
)
from app.services.permissions import PermissionSet, compute_permissions
from app.services.scope import Scope, compute_scope

router = APIRouter(prefix="/merchandise", tags=["client-services"])
admin_router = APIRouter(prefix="/admin/merchandise-requests", tags=["admin", "client-services"])

_LABELS = {item.key: item.label for item in MERCHANDISE_CATALOGUE}


def get_transport(settings: Settings = Depends(get_settings)) -> TicketTransport:
    """Overridable in tests; production picks null/hubspot from settings."""
    return get_ticket_transport(settings)


def _require_enabled(settings: Settings) -> None:
    if not settings.merchandise_requests_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _actor_client_ids(db: Session, actor: User, settings: Settings) -> set[uuid.UUID]:
    return merchandise_eligible_client_ids(
        db,
        compute_scope(db, actor, settings=settings),
        compute_permissions(db, actor, settings=settings),
        settings,
    )


def _normalised_details(item_key: str, payload: MerchandiseRequestIn) -> dict[str, str]:
    """Validated category details as plain strings; {} when none supplied.
    Fields the category does not accept are refused, never silently kept."""
    if payload.details is None:
        return {}
    supplied = payload.details.model_dump(exclude_none=True)
    supplied = {k: v for k, v in supplied.items() if not (isinstance(v, str) and v == "")}
    allowed = set(CATEGORY_DETAIL_FIELDS.get(item_key, ()))
    unexpected = sorted(set(supplied) - allowed)
    if unexpected:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"These details do not apply to the selected item: {', '.join(unexpected)}.",
        )
    if "delivery_date" in supplied and supplied["delivery_date"] < datetime.now(UTC).date():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The delivery date cannot be in the past."
        )
    out: dict[str, str] = {}
    for key, value in supplied.items():
        if key == "value":
            out[key] = f"{value:.2f}"
        elif key == "delivery_date":
            out[key] = value.isoformat()
        else:
            out[key] = str(value)
    return out


def _is_dev(settings: Settings) -> bool:
    return settings.environment in ("dev", "azure-dev", "test")


def _message(req: MerchandiseRequest, settings: Settings) -> str:
    if req.status == STATUS_SUBMITTED:
        return f"Your request {req.reference} has been received by Dijital Team."
    if req.status == STATUS_RECORDED_ONLY:
        if _is_dev(settings):
            return "Request recorded in DEV — HubSpot submission is disabled."
        return f"Request {req.reference} recorded — HubSpot submission is disabled in this environment."
    if req.status == STATUS_UNCERTAIN:
        return (
            f"We're confirming request {req.reference} with Dijital Team. Please don't submit it again — "
            "check its status shortly."
        )
    if req.status == STATUS_PENDING:
        return f"Request {req.reference} is being submitted. Please wait a moment."
    return f"Request {req.reference} could not be submitted. Please try again."


def _out(req: MerchandiseRequest, settings: Settings) -> MerchandiseRequestOut:
    return MerchandiseRequestOut(
        id=req.id,
        reference=req.reference,
        status=req.status,
        client_id=req.client_id,
        item_key=req.item_key,
        item_label=_LABELS.get(req.item_key, req.item_key),
        quantity=req.quantity or 1,
        custom_item_name=req.custom_item_name,
        details=req.details or {},
        submitted_at=req.submitted_at,
        created_at=req.created_at,
        hubspot_ticket_id=req.hubspot_ticket_id if req.status == STATUS_SUBMITTED else None,
        message=_message(req, settings),
    )


# --------------------------------------------------------------------------- #
# Customer                                                                    #
# --------------------------------------------------------------------------- #
@router.get("/catalogue", response_model=MerchandiseCatalogueOut)
def read_catalogue(
    actor: User = Depends(get_current_user),
    view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    effective_scope: Scope = Depends(get_scope),
    effective_permissions: PermissionSet = Depends(get_client_service_permissions),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MerchandiseCatalogueOut:
    """Read-only. During View-As the previewed customer's clients are shown
    (read_only=True) so an administrator can inspect the form; submission
    stays refused by create_merchandise_request (v2.17.2)."""
    _require_enabled(settings)
    if view_as is not None:
        client_ids = merchandise_eligible_client_ids(db, effective_scope, effective_permissions, settings)
    else:
        client_ids = _actor_client_ids(db, actor, settings)
    if not client_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    clients = db.query(Client.id, Client.name).filter(Client.id.in_(client_ids)).order_by(Client.name).all()
    return MerchandiseCatalogueOut(
        items=[
            MerchandiseItemOut(
                key=i.key,
                label=i.label,
                description=i.description,
                detail_fields=list(CATEGORY_DETAIL_FIELDS.get(i.key, ())),
            )
            for i in available_items(settings)
        ],
        eligible_clients=[MerchandiseClientOut(id=c.id, name=c.name) for c in clients],
        ticket_mode=settings.hubspot_transport,
        read_only=view_as is not None,
    )


@router.post("/requests", response_model=MerchandiseRequestOut, status_code=status.HTTP_201_CREATED)
def create_merchandise_request(
    payload: MerchandiseRequestIn,
    response: Response,
    actor: User = Depends(get_current_user),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    transport: TicketTransport = Depends(get_transport),
) -> MerchandiseRequestOut:
    _require_enabled(settings)
    if payload.client_id not in _actor_client_ids(db, actor, settings):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    item = item_by_key(payload.item_key, settings)
    if item is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown merchandise item.")
    client = db.query(Client).filter(Client.id == payload.client_id).one()
    comment = (payload.comment or "").strip() or None
    custom_item_name = (payload.custom_item_name or "").strip() or None
    details = _normalised_details(item.key, payload)
    if item.key == CUSTOM_ITEM_KEY:
        if custom_item_name is None or len(custom_item_name) < 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Enter the name of the item you need.",
            )
        if comment is None or len(comment) < CUSTOM_DESCRIPTION_MIN_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Describe your request (at least {CUSTOM_DESCRIPTION_MIN_LENGTH} characters).",
            )
    elif custom_item_name is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A custom item name is only used for Other / Custom Request.",
        )

    is_replay = (
        db.query(MerchandiseRequest.id)
        .filter(MerchandiseRequest.idempotency_key == payload.idempotency_key)
        .first()
        is not None
    )
    if (
        not is_replay
        and requests_in_last_hour(db, actor.id) >= settings.merchandise_max_requests_per_user_per_hour
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You've submitted several requests recently. Please try again later.",
        )
    try:
        outcome = submit_request(
            db,
            actor=actor,
            client=client,
            item=item,
            comment=comment,
            quantity=payload.quantity,
            custom_item_name=custom_item_name,
            details=details,
            idempotency_key=payload.idempotency_key,
            transport=transport,
            settings=settings,
        )
    except MerchandiseConflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This request reference was already used for a different request. Please reload the form.",
        ) from None

    req = outcome.request
    if req.status == STATUS_PENDING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_message(req, settings))
    if req.status == STATUS_FAILED:
        # No ticket exists; the same form (same key) may simply be retried.
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=_message(req, settings))
    if req.status == STATUS_UNCERTAIN:
        response.status_code = status.HTTP_202_ACCEPTED
    elif not outcome.created:
        response.status_code = status.HTTP_200_OK
    return _out(req, settings)


# --------------------------------------------------------------------------- #
# Management log (merchandise_requests.view)                                  #
# --------------------------------------------------------------------------- #
_view = require_permission(PERM_MERCHANDISE_REQUESTS_VIEW)


def _admin_out(db: Session, rows: list[MerchandiseRequest]) -> list[AdminMerchandiseRequestOut]:
    names = (
        dict(db.query(Client.id, Client.name).filter(Client.id.in_({r.client_id for r in rows})).all())
        if rows
        else {}
    )
    return [
        AdminMerchandiseRequestOut(
            id=r.id,
            reference=r.reference,
            status=r.status,
            client_id=r.client_id,
            client_name=names.get(r.client_id, ""),
            item_key=r.item_key,
            item_label=_LABELS.get(r.item_key, r.item_key),
            requester_name=r.requester_name,
            requester_email=r.requester_email,
            comment=r.comment,
            quantity=r.quantity or 1,
            custom_item_name=r.custom_item_name,
            details=r.details or {},
            hubspot_ticket_id=r.hubspot_ticket_id,
            attempt_count=r.attempt_count,
            last_error_code=r.last_error_code,
            last_error=r.last_error,
            environment=r.environment,
            created_at=r.created_at,
            submitted_at=r.submitted_at,
            last_attempt_at=r.last_attempt_at,
            reconciled_at=r.reconciled_at,
        )
        for r in rows
    ]


def _admin_get(db: Session, request_id: uuid.UUID) -> MerchandiseRequest:
    req = db.query(MerchandiseRequest).filter(MerchandiseRequest.id == request_id).first()
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")
    return req


@admin_router.get("/form-preview", response_model=MerchandiseCatalogueOut)
def admin_preview_request_form(
    admin: User = Depends(_view),
    settings: Settings = Depends(get_settings),
) -> MerchandiseCatalogueOut:
    """Read-only preview of the customer form for Management users with no
    client relationship of their own (v2.19.0). Catalogue only: no client is
    listed and nothing can be submitted - submission still requires the REAL
    actor's own Client User/Client Manager relationship."""
    _require_enabled(settings)
    return MerchandiseCatalogueOut(
        items=[
            MerchandiseItemOut(
                key=i.key,
                label=i.label,
                description=i.description,
                detail_fields=list(CATEGORY_DETAIL_FIELDS.get(i.key, ())),
            )
            for i in available_items(settings)
        ],
        eligible_clients=[],
        ticket_mode=settings.hubspot_transport,
        read_only=True,
    )


@admin_router.get("", response_model=AdminMerchandiseRequestPage)
def admin_list_requests(
    status_filter: str | None = Query(default=None, alias="status"),
    client_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    admin: User = Depends(_view),
    db: Session = Depends(get_db),
) -> AdminMerchandiseRequestPage:
    query = db.query(MerchandiseRequest)
    if status_filter:
        if status_filter not in MERCHANDISE_STATUSES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown status")
        query = query.filter(MerchandiseRequest.status == status_filter)
    if client_id:
        query = query.filter(MerchandiseRequest.client_id == client_id)
    total = query.count()
    rows = (
        query.order_by(MerchandiseRequest.created_at.desc(), MerchandiseRequest.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return AdminMerchandiseRequestPage(items=_admin_out(db, rows), total=total, page=page, page_size=page_size)


@admin_router.post("/{request_id}/reconcile", response_model=AdminMerchandiseRequestOut)
def admin_reconcile(
    request_id: uuid.UUID,
    admin: User = Depends(_view),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    transport: TicketTransport = Depends(get_transport),
) -> AdminMerchandiseRequestOut:
    """Search HubSpot for an UNCERTAIN request's ticket (read-only on HubSpot)."""
    req = _admin_get(db, request_id)
    if req.status != STATUS_UNCERTAIN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only uncertain requests can be reconciled."
        )
    reconcile(db, req, transport=transport, actor_id=admin.id)
    return _admin_out(db, [req])[0]


@admin_router.post("/{request_id}/release", response_model=AdminMerchandiseRequestOut)
def admin_release(
    request_id: uuid.UUID,
    payload: AdminResolveIn,
    admin: User = Depends(_view),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
) -> AdminMerchandiseRequestOut:
    """Confirmed in HubSpot that NO ticket exists: let the requester retry."""
    req = _admin_get(db, request_id)
    if not admin_release_for_retry(db, req, actor_id=admin.id, note=payload.note):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only uncertain requests can be released."
        )
    return _admin_out(db, [req])[0]


@admin_router.post("/{request_id}/link-ticket", response_model=AdminMerchandiseRequestOut)
def admin_link(
    request_id: uuid.UUID,
    payload: AdminLinkTicketIn,
    admin: User = Depends(_view),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
) -> AdminMerchandiseRequestOut:
    """Found the ticket in HubSpot manually: record it against the request."""
    req = _admin_get(db, request_id)
    if not admin_link_ticket(db, req, actor_id=admin.id, ticket_id=payload.hubspot_ticket_id, note=payload.note):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only uncertain requests can be linked.")
    return _admin_out(db, [req])[0]
