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

import base64
import hashlib
import json
import logging
import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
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
from app.integrations.hubspot.client import (
    TicketTransport,
    check_hubspot_configuration,
    get_ticket_transport,
    hubspot_ready,
    list_hubspot_owners,
)
from app.models.client import Client
from app.models.merchandise_catalogue import MerchandiseRequestArtwork
from app.models.merchandise_request import (
    MERCHANDISE_STATUSES,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RECORDED_ONLY,
    STATUS_SUBMITTED,
    STATUS_UNCERTAIN,
    MerchandiseRequest,
)
from app.models.notification_event import MerchandiseNotificationEvent
from app.models.rbac import PERM_MERCHANDISE_REQUESTS_MANAGE, PERM_MERCHANDISE_REQUESTS_VIEW
from app.models.stage_transition import MerchandiseStageTransition
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.schemas.merchandise import (
    AdminLinkTicketIn,
    AdminMerchandiseRequestDetailOut,
    AdminMerchandiseRequestListItem,
    AdminMerchandiseRequestListPage,
    AdminMerchandiseRequestOut,
    AdminMerchandiseRequestPage,
    AdminResolveIn,
    DirectoryOwnerMatchOut,
    DirectoryPersonOut,
    DirectoryRecipientOut,
    DirectoryRecipientSearchOut,
    DirectorySearchOut,
    HubSpotCheckItemOut,
    HubSpotCheckOut,
    HubSpotOwnerConfigOut,
    HubSpotOwnersOut,
    MerchandiseCatalogueOut,
    MerchandiseClientOut,
    MerchandiseItemOut,
    MerchandiseMyRequestOut,
    MerchandiseMyRequestsPage,
    MerchandiseRequestIn,
    MerchandiseRequestOut,
    NotificationConfigOut,
    NotificationEventSummaryOut,
    SetHubSpotOwnerIn,
    SetNotificationConfigIn,
    StageTransitionOut,
)
from app.schemas.merchandise_catalogue import ArtworkOut
from app.services.audit import record_audit_event
from app.services.client_services import (
    merchandise_eligible_client_ids,
    merchandise_requires_client_selection,
)
from app.services.content_storage import get_merchandise_artwork_storage
from app.services.document_sniff import PDF_CONTENT_TYPE, sniff_pdf
from app.services.image_sniff import sniff_image_content_type
from app.services.merchandise import (
    MerchandiseConflict,
    admin_link_ticket,
    admin_release_for_retry,
    reconcile,
    requests_in_last_hour,
    submit_request,
)
from app.services.merchandise_catalogue import (
    BRANDED_ITEM_KEY,
    CATEGORY_DETAIL_FIELDS,
    CUSTOM_DESCRIPTION_MIN_LENGTH,
    CUSTOM_ITEM_KEY,
    ITEM_LABELS,
    RETIRED_ITEMS,
    available_items,
    item_by_key,
)
from app.services.merchandise_products import (
    CatalogueUnavailable,
    customer_products,
    primary_image_url_for_product,
    resolve_selection,
    selection_snapshot,
)
from app.services.permissions import PermissionSet, compute_permissions
from app.services.runtime_config import (
    CONFIG_HUBSPOT_OWNER,
    CONFIG_NOTIFICATION_RECIPIENTS,
    get_hubspot_owner_id,
    get_notification_recipients,
    get_runtime_config,
    set_runtime_config,
)
from app.services.scope import Scope, compute_scope

router = APIRouter(prefix="/merchandise", tags=["client-services"])
admin_router = APIRouter(prefix="/admin/merchandise-requests", tags=["admin", "client-services"])

logger = logging.getLogger(__name__)

_LABELS = ITEM_LABELS
# Customer branding artwork (Branded Merchandise): images or a PDF only.
_ARTWORK_TYPES = ("image/png", "image/jpeg", PDF_CONTENT_TYPE)
_ARTWORK_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", PDF_CONTENT_TYPE: ".pdf"}
_MAX_UNATTACHED_ARTWORK_PER_USER = 10


def get_transport(settings: Settings = Depends(get_settings)) -> TicketTransport:
    """Overridable in tests; production picks null/hubspot from settings."""
    return get_ticket_transport(settings)


def get_hubspot_checker(settings: Settings = Depends(get_settings)):
    """Overridable in tests (never reaches HubSpot there)."""
    return lambda: check_hubspot_configuration(settings)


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


def _artwork_out(art: MerchandiseRequestArtwork | None) -> ArtworkOut | None:
    if art is None:
        return None
    return ArtworkOut(
        id=art.id,
        original_filename=art.original_filename,
        content_type=art.content_type,
        size_bytes=art.size_bytes,
    )


def _artworks(db: Session, request_ids: list[uuid.UUID]) -> dict[uuid.UUID, MerchandiseRequestArtwork]:
    if not request_ids:
        return {}
    rows = db.query(MerchandiseRequestArtwork).filter(MerchandiseRequestArtwork.request_id.in_(request_ids)).all()
    return {a.request_id: a for a in rows}


def _out(req: MerchandiseRequest, settings: Settings, db: Session | None = None) -> MerchandiseRequestOut:
    artwork = _artworks(db, [req.id]).get(req.id) if db is not None else None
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
        product_snapshot=req.product_snapshot or None,
        artwork=_artwork_out(artwork),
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
    # Ineligible authenticated users (e.g. DIJI_CS without CLIENT_USER/CLIENT_MANAGER role)
    # see the catalogue in read-only mode with an empty eligible_clients list.
    # Only raise 404 when the feature is disabled outright (handled by _require_enabled above)
    # or when there are literally no clients at all in the system (should not happen).
    actor_has_any_client_access = (
        bool(effective_scope.client_relationships) if view_as is None else bool(client_ids)
    )
    if not client_ids and not actor_has_any_client_access and view_as is None:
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
        # A requester outside HUBSPOT_LIVE_REQUESTERS is recorded only, so the
        # form tells them so (v2.21.0).
        ticket_mode=settings.hubspot_transport if settings.hubspot_requester_allowed(actor.email) else "null",
        # read_only when: (a) View-As active, or (b) authenticated user has no
        # eligible clients of the right relationship type (CLIENT_USER/CLIENT_MANAGER).
        # The catalogue is shown so ineligible users (e.g. DIJI_CS) can see what it
        # looks like, but the submit endpoint will refuse them.
        read_only=view_as is not None or not bool(_actor_client_ids(db, actor, settings)),
        client_selection_required=merchandise_requires_client_selection(
            effective_permissions if view_as is not None else compute_permissions(db, actor, settings=settings)
        ),
        products=customer_products(db),
        artwork_max_bytes=settings.merchandise_artwork_max_bytes,
        artwork_types=list(_ARTWORK_TYPES),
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
    replayed = (
        db.query(MerchandiseRequest).filter(MerchandiseRequest.idempotency_key == payload.idempotency_key).first()
    )
    item = item_by_key(payload.item_key, settings)
    if item is None and replayed is not None and replayed.item_key == payload.item_key:
        # A retry of a request recorded under a since-retired category (e.g.
        # "t_shirt") must still settle exactly as originally recorded.
        item = next((i for i in RETIRED_ITEMS if i.key == payload.item_key), None)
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

    product_snapshot: dict | None = None
    artwork: MerchandiseRequestArtwork | None = None
    if item.key == BRANDED_ITEM_KEY:
        if payload.product_id is None or payload.variant_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Choose a product and one of its options.",
            )
        same_selection = replayed is not None and (replayed.product_id, replayed.variant_id) == (
            payload.product_id,
            payload.variant_id,
        )
        if same_selection:
            # Replaying the same form: the selection was validated (and
            # snapshotted) when it was first recorded; a later catalogue change
            # must not turn a retry into a refusal or a different request.
            product_snapshot = replayed.product_snapshot
        else:
            try:
                selection = resolve_selection(db, payload.product_id, payload.variant_id)
            except CatalogueUnavailable as exc:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message) from None
            product_snapshot = selection_snapshot(selection, db)
        if payload.artwork_id is not None:
            artwork = (
                db.query(MerchandiseRequestArtwork)
                .filter(
                    MerchandiseRequestArtwork.id == payload.artwork_id,
                    MerchandiseRequestArtwork.uploaded_by_user_id == actor.id,
                    MerchandiseRequestArtwork.client_id == client.id,
                )
                .first()
            )
            attached_elsewhere = artwork is not None and artwork.request_id is not None and (
                replayed is None or artwork.request_id != replayed.id
            )
            if artwork is None or attached_elsewhere:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The artwork file is no longer available. Please upload it again.",
                )
    elif payload.product_id is not None or payload.variant_id is not None or payload.artwork_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Products, options and artwork only apply to Branded Merchandise.",
        )

    is_replay = replayed is not None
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
            product_id=payload.product_id if item.key == BRANDED_ITEM_KEY else None,
            variant_id=payload.variant_id if item.key == BRANDED_ITEM_KEY else None,
            product_snapshot=product_snapshot,
            artwork=artwork,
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
    return _out(req, settings, db)


@router.post("/artwork", response_model=ArtworkOut, status_code=status.HTTP_201_CREATED)
async def upload_artwork(
    client_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    actor: User = Depends(get_current_user),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ArtworkOut:
    """Optional branding artwork for a Branded Merchandise request (PNG, JPEG
    or PDF). Bound to the REAL uploader and one of their own eligible clients;
    attached when the request is submitted. Stored privately in its own
    container - never reachable through any catalogue endpoint."""
    _require_enabled(settings)
    if client_id not in _actor_client_ids(db, actor, settings):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    _sweep_orphaned_artwork(db, settings)
    pending = (
        db.query(MerchandiseRequestArtwork)
        .filter(
            MerchandiseRequestArtwork.uploaded_by_user_id == actor.id,
            MerchandiseRequestArtwork.request_id.is_(None),
        )
        .count()
    )
    if pending >= _MAX_UNATTACHED_ARTWORK_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You have several unsent artwork uploads. Submit or remove them before uploading more.",
        )
    limit = settings.merchandise_artwork_max_bytes
    body = await file.read(limit + 1)
    if len(body) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"The file exceeds the {limit // (1024 * 1024)} MB limit.",
        )
    if not body:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file is empty.")
    sniffed = sniff_image_content_type(body)
    content_type = sniffed if sniffed in ("image/png", "image/jpeg") else None
    if content_type is None and sniff_pdf(body):
        content_type = PDF_CONTENT_TYPE
    name = (file.filename or "").strip()
    ext = name.lower()[name.rfind(".") :] if "." in name else ""
    expected_ext = {"image/png": {".png"}, "image/jpeg": {".jpg", ".jpeg"}, PDF_CONTENT_TYPE: {".pdf"}}
    if content_type is None or ext not in expected_ext[content_type]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Artwork must be a PNG, JPEG or PDF file.",
        )
    object_name = f"{uuid.uuid4().hex}{_ARTWORK_EXTENSIONS[content_type]}"
    storage = get_merchandise_artwork_storage(settings)
    try:
        storage.write(object_name, body)
    except Exception:
        logger.exception("merchandise artwork write failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The file could not be stored right now. Please try again.",
        ) from None
    art = MerchandiseRequestArtwork(
        client_id=client_id,
        uploaded_by_user_id=actor.id,
        original_filename=_safe_display_name(name),
        storage_object_name=object_name,
        content_type=content_type,
        size_bytes=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
    )
    db.add(art)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(object_name)
        raise
    return _artwork_out(art)


@router.delete("/artwork/{artwork_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_artwork(
    artwork_id: uuid.UUID,
    actor: User = Depends(get_current_user),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Remove the uploader's own artwork before it is attached to a request."""
    _require_enabled(settings)
    art = (
        db.query(MerchandiseRequestArtwork)
        .filter(
            MerchandiseRequestArtwork.id == artwork_id,
            MerchandiseRequestArtwork.uploaded_by_user_id == actor.id,
            MerchandiseRequestArtwork.request_id.is_(None),
        )
        .first()
    )
    if art is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artwork not found")
    name = art.storage_object_name
    db.delete(art)
    db.commit()
    _delete_artwork_object(name, settings)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _safe_display_name(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return (base or "artwork")[:255]


def _delete_artwork_object(name: str, settings: Settings) -> None:
    try:
        get_merchandise_artwork_storage(settings).delete(name)
    except Exception:  # an unreferenced object only; logged for cleanup
        logger.exception("merchandise artwork cleanup failed (object %s)", name)


def _sweep_orphaned_artwork(db: Session, settings: Settings, limit: int = 20) -> int:
    """Orphan cleanup: artwork uploaded but never attached to a submitted
    request is removed after MERCHANDISE_ARTWORK_ORPHAN_HOURS. Runs
    opportunistically (bounded) on each upload - no scheduler dependency."""
    cutoff = datetime.now(UTC) - timedelta(hours=settings.merchandise_artwork_orphan_hours)
    rows = (
        db.query(MerchandiseRequestArtwork)
        .filter(MerchandiseRequestArtwork.request_id.is_(None), MerchandiseRequestArtwork.created_at < cutoff)
        .limit(limit)
        .all()
    )
    names = [r.storage_object_name for r in rows]
    for r in rows:
        db.delete(r)
    if rows:
        db.commit()
        for n in names:
            _delete_artwork_object(n, settings)
    return len(rows)


# --------------------------------------------------------------------------- #
# My Requests (customer history, keyset-paginated)                            #
# --------------------------------------------------------------------------- #
_MY_REQUESTS_PAGE_SIZE = 20


def _encode_cursor(created_at: datetime, request_id: uuid.UUID) -> str:
    payload = json.dumps({"c": created_at.isoformat(), "i": str(request_id)})
    return base64.urlsafe_b64encode(payload.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID] | None:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        return datetime.fromisoformat(payload["c"]), uuid.UUID(payload["i"])
    except Exception:  # noqa: BLE001
        return None


def _my_request_out(
    req: MerchandiseRequest,
    settings: Settings,
    artwork: MerchandiseRequestArtwork | None,
    client_name: str = "",
    db: "Session | None" = None,
) -> MerchandiseMyRequestOut:
    snap = req.product_snapshot or {}
    item_label = _LABELS.get(req.item_key, req.item_key)
    stage_name = req.fulfilment_stage_name
    return MerchandiseMyRequestOut(
        id=req.id,
        reference=req.reference,
        status=req.status,
        client_id=req.client_id,
        client_name=client_name,
        item_key=req.item_key,
        item_label=item_label,
        item_display_name=item_label,
        quantity=req.quantity or 1,
        custom_item_name=req.custom_item_name,
        comment=req.comment,
        details=req.details or {},
        product_snapshot=snap or None,
        product_name=snap.get("product_name"),
        variant_description=snap.get("variant_label"),
        product_thumbnail_url=(
            _resolve_thumbnail(db, req) if db is not None
            else _thumbnail_url_from_snapshot(snap or {})
        ),
        has_artwork=artwork is not None,
        artwork=_artwork_out(artwork),
        submitted_at=req.submitted_at,
        created_at=req.created_at,
        hubspot_ticket_id=req.hubspot_ticket_id if req.status == STATUS_SUBMITTED else None,
        fulfilment_stage=req.fulfilment_stage,
        fulfilment_stage_name=stage_name,
        fulfilment_synced_label=_STAGE_DISPLAY.get(stage_name, None) if stage_name else None,
        fulfilment_last_stage_changed_at=req.fulfilment_last_stage_changed_at,
        message=_message(req, settings),
    )


@router.get("/my-requests", response_model=MerchandiseMyRequestsPage)
def list_my_requests(
    cursor: str | None = Query(default=None),
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MerchandiseMyRequestsPage:
    """Customer's own request history, newest-first, keyset-paginated (v2.25.0)."""
    _require_enabled(settings)
    q = (
        db.query(MerchandiseRequest)
        .filter(MerchandiseRequest.requester_user_id == actor.id)
        .order_by(MerchandiseRequest.created_at.desc(), MerchandiseRequest.id.desc())
    )
    if cursor:
        parsed = _decode_cursor(cursor)
        if parsed is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cursor.")
        c_at, c_id = parsed
        q = q.filter(
            (MerchandiseRequest.created_at < c_at)
            | ((MerchandiseRequest.created_at == c_at) & (MerchandiseRequest.id < c_id))
        )
    rows = q.limit(_MY_REQUESTS_PAGE_SIZE + 1).all()
    has_more = len(rows) > _MY_REQUESTS_PAGE_SIZE
    page = rows[:_MY_REQUESTS_PAGE_SIZE]
    artworks = _artworks(db, [r.id for r in page])
    total_count = q.count() if not cursor else 0
    client_names = (
        dict(db.query(Client.id, Client.name).filter(Client.id.in_({r.client_id for r in page})).all())
        if page else {}
    )
    next_cursor = _encode_cursor(page[-1].created_at, page[-1].id) if has_more and page else None
    return MerchandiseMyRequestsPage(
        items=[
            _my_request_out(r, settings, artworks.get(r.id), client_names.get(r.client_id, ""), db=db)
            for r in page
        ],
        next_cursor=next_cursor,
        total_count=total_count,
    )


@router.get("/my-requests/{request_id}", response_model=MerchandiseMyRequestOut)
def get_my_request(
    request_id: uuid.UUID,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MerchandiseMyRequestOut:
    """Detail view of a single request belonging to the actor (v2.25.0)."""
    _require_enabled(settings)
    req = (
        db.query(MerchandiseRequest)
        .filter(MerchandiseRequest.id == request_id, MerchandiseRequest.requester_user_id == actor.id)
        .first()
    )
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")
    artwork = _artworks(db, [req.id]).get(req.id)
    client_name = db.query(Client.name).filter(Client.id == req.client_id).scalar() or ""
    return _my_request_out(req, settings, artwork, client_name, db=db)


# --------------------------------------------------------------------------- #
# Management log (merchandise_requests.view / manage)                         #
# --------------------------------------------------------------------------- #
_STAGE_DISPLAY: dict[str, str] = {
    "New": "Received",
    "In Progress": "In Progress",
    "Waiting on Client": "Waiting on You",
    "Ordered": "Ordered",
    "Completed": "Completed",
}
_view = require_permission(PERM_MERCHANDISE_REQUESTS_VIEW)
_manage = require_permission(PERM_MERCHANDISE_REQUESTS_MANAGE)


try:
    from cachetools import TTLCache
    _owners_cache: TTLCache = TTLCache(maxsize=1, ttl=600)
except ImportError:
    _owners_cache = {}  # type: ignore[assignment]


def _hubspot_ticket_url(ticket_id: str | None, portal_id: str = "") -> str | None:
    if not ticket_id or not portal_id:
        return None
    return f"https://app.hubspot.com/contacts/{portal_id}/record/0-5/{ticket_id}"


def _thumbnail_url_from_snapshot(snapshot: dict | None) -> str | None:
    if not snapshot:
        return None
    # v2.25.3+: product_image_url captured at submission time
    return (
        snapshot.get("product_image_url")
        or snapshot.get("thumbnail_url")
        or snapshot.get("image_url")
    )


def _resolve_thumbnail(db: Session, req: "MerchandiseRequest") -> str | None:
    """Return the best available thumbnail URL for a request.

    Prefers the URL frozen in the snapshot (captured since v2.25.3).
    Falls back to a live lookup from product_id for historical requests.
    """
    from_snap = _thumbnail_url_from_snapshot(req.product_snapshot)
    if from_snap:
        return from_snap
    if req.product_id is not None:
        return primary_image_url_for_product(db, req.product_id)
    return None


def _admin_out(db: Session, rows: list[MerchandiseRequest]) -> list[AdminMerchandiseRequestOut]:
    artworks = _artworks(db, [r.id for r in rows])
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
            product_id=r.product_id,
            variant_id=r.variant_id,
            product_snapshot=r.product_snapshot or None,
            artwork=_artwork_out(artworks.get(r.id)),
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
    db: Session = Depends(get_db),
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
        products=customer_products(db),
        artwork_max_bytes=settings.merchandise_artwork_max_bytes,
        artwork_types=list(_ARTWORK_TYPES),
    )


@admin_router.get("/hubspot-check", response_model=HubSpotCheckOut)
def admin_hubspot_check(
    admin: User = Depends(_view),
    settings: Settings = Depends(get_settings),
    checker=Depends(get_hubspot_checker),
) -> HubSpotCheckOut:
    """
    v2.21.0: read-only verification of this environment's HubSpot setup with
    the application's own credential - account, ticket pipeline and stage,
    owner and reference property. GET requests only: never creates, updates
    or deletes anything in HubSpot, and never returns the credential. Works
    while HUBSPOT_TRANSPORT=null, so a destination can be verified before
    live ticket creation is switched on.
    """
    _require_enabled(settings)
    checks = checker()
    return HubSpotCheckOut(
        environment=settings.environment,
        transport=settings.hubspot_transport,
        test_tickets=settings.hubspot_test_tickets,
        link_records=settings.hubspot_link_records,
        live_requesters=len(settings.hubspot_live_requester_emails),
        ready=hubspot_ready(checks),
        checked_at=datetime.now(UTC),
        checks=[HubSpotCheckItemOut(**c) for c in checks],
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


@admin_router.get("/{request_id}/artwork")
def admin_download_artwork(
    request_id: uuid.UUID,
    admin: User = Depends(_view),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Staff retrieval of a request's branding artwork (merchandise_requests.view).
    Always a download (attachment), sandboxed, never cached."""
    req = _admin_get(db, request_id)
    art = _artworks(db, [req.id]).get(req.id)
    body = get_merchandise_artwork_storage(settings).read(art.storage_object_name) if art else None
    if art is None or body is None:
        if art is not None:
            logger.error("merchandise artwork %s: stored object missing", art.id)
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artwork not found")
    name = art.original_filename
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    ascii_name = re.sub(r"[^A-Za-z0-9._ ()-]", "_", ascii_name).strip() or "artwork"
    return Response(
        content=body,
        media_type=art.content_type,
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox",
        },
    )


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


# --------------------------------------------------------------------------- #
# v2.25.1: Enriched admin list + detail                                       #
# --------------------------------------------------------------------------- #

def _admin_list_item_out(
    db: Session,
    rows: list[MerchandiseRequest],
    portal_id: str = "",
) -> list[AdminMerchandiseRequestListItem]:
    artworks = _artworks(db, [r.id for r in rows])
    names = (
        dict(db.query(Client.id, Client.name).filter(Client.id.in_({r.client_id for r in rows})).all())
        if rows
        else {}
    )
    return [
        AdminMerchandiseRequestListItem(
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
            product_id=r.product_id,
            variant_id=r.variant_id,
            product_snapshot=r.product_snapshot or None,
            artwork=_artwork_out(artworks.get(r.id)),
            hubspot_ticket_id=r.hubspot_ticket_id,
            attempt_count=r.attempt_count,
            last_error_code=r.last_error_code,
            last_error=r.last_error,
            environment=r.environment,
            created_at=r.created_at,
            submitted_at=r.submitted_at,
            last_attempt_at=r.last_attempt_at,
            reconciled_at=r.reconciled_at,
            fulfilment_stage=r.fulfilment_stage,
            fulfilment_stage_name=r.fulfilment_stage_name,
            fulfilment_last_sync_at=r.fulfilment_last_sync_at,
            thumbnail_url=_resolve_thumbnail(db, r),
            hubspot_ticket_url=_hubspot_ticket_url(r.hubspot_ticket_id, portal_id),
        )
        for r in rows
    ]


@admin_router.get("/enriched", response_model=AdminMerchandiseRequestListPage)
def admin_list_requests_enriched(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status"),
    client_id: uuid.UUID | None = Query(default=None),
    admin: User = Depends(_view),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminMerchandiseRequestListPage:
    """Enriched paginated list with fulfilment stage, thumbnail, HubSpot URL."""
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
    return AdminMerchandiseRequestListPage(
        items=_admin_list_item_out(db, rows, portal_id=settings.hubspot_expected_portal_id),
        total=total,
        page=page,
        page_size=page_size,
    )


@admin_router.get("/{request_id}/detail", response_model=AdminMerchandiseRequestDetailOut)
def admin_get_request_detail(
    request_id: uuid.UUID,
    admin: User = Depends(_view),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminMerchandiseRequestDetailOut:
    """Enriched detail view with fulfilment timeline (stage transitions + notification events)."""
    req = _admin_get(db, request_id)
    art = _artworks(db, [req.id]).get(req.id)
    client_name = (
        db.query(Client.name).filter(Client.id == req.client_id).scalar() or ""
    )
    transitions = (
        db.query(MerchandiseStageTransition)
        .filter(MerchandiseStageTransition.request_id == req.id)
        .order_by(MerchandiseStageTransition.observed_at.asc())
        .all()
    )
    events = (
        db.query(MerchandiseNotificationEvent)
        .filter(MerchandiseNotificationEvent.source_id == req.id)
        .order_by(MerchandiseNotificationEvent.created_at.asc())
        .all()
    )
    return AdminMerchandiseRequestDetailOut(
        id=req.id,
        reference=req.reference,
        status=req.status,
        client_id=req.client_id,
        client_name=client_name,
        item_key=req.item_key,
        item_label=_LABELS.get(req.item_key, req.item_key),
        requester_name=req.requester_name,
        requester_email=req.requester_email,
        comment=req.comment,
        quantity=req.quantity or 1,
        custom_item_name=req.custom_item_name,
        details=req.details or {},
        product_id=req.product_id,
        variant_id=req.variant_id,
        product_snapshot=req.product_snapshot or None,
        artwork=_artwork_out(art),
        hubspot_ticket_id=req.hubspot_ticket_id,
        attempt_count=req.attempt_count,
        last_error_code=req.last_error_code,
        last_error=req.last_error,
        environment=req.environment,
        created_at=req.created_at,
        submitted_at=req.submitted_at,
        last_attempt_at=req.last_attempt_at,
        reconciled_at=req.reconciled_at,
        fulfilment_stage=req.fulfilment_stage,
        fulfilment_stage_name=req.fulfilment_stage_name,
        fulfilment_last_sync_at=req.fulfilment_last_sync_at,
        thumbnail_url=_resolve_thumbnail(db, req),
        hubspot_ticket_url=_hubspot_ticket_url(req.hubspot_ticket_id, settings.hubspot_expected_portal_id),
        stage_transitions=[
            StageTransitionOut(
                id=t.id,
                from_stage=t.from_stage,
                to_stage=t.to_stage,
                to_stage_name=t.to_stage_name,
                observed_at=t.observed_at,
                hubspot_updated_at=t.hubspot_updated_at,
            )
            for t in transitions
        ],
        notification_events=[
            NotificationEventSummaryOut(
                id=e.id,
                event_type=e.event_type,
                status=e.status,
                sent_at=e.sent_at,
                attempts=e.attempts,
                recipient_count=e.recipient_count,
            )
            for e in events
        ],
    )


# --------------------------------------------------------------------------- #
# v2.25.1: HubSpot owner config (merchandise_requests.manage)                 #
# --------------------------------------------------------------------------- #

@admin_router.get("/hubspot/owners", response_model=HubSpotOwnersOut)
def admin_list_hubspot_owners(
    admin: User = Depends(_manage),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HubSpotOwnersOut:
    """List HubSpot owners for the connected portal (10-min TTL cache)."""
    cache_key = f"owners:{settings.environment}"
    if cache_key not in _owners_cache:
        raw = list_hubspot_owners(settings)
        _owners_cache[cache_key] = [
            {
                "id": str(o.get("id", "")),
                "email": o.get("email", ""),
                "first_name": o.get("firstName", ""),
                "last_name": o.get("lastName", ""),
                "is_active": not o.get("archived", False),
            }
            for o in raw
            if o.get("id")
        ]
    owners = _owners_cache[cache_key]
    current_id = get_hubspot_owner_id(db, settings)
    cfg = get_runtime_config(db, CONFIG_HUBSPOT_OWNER, settings.environment)
    source: str
    if cfg is not None:
        source = "db"
    elif settings.hubspot_ticket_owner_id:
        source = "env"
    else:
        source = "none"
    current_name: str | None = None
    if current_id:
        matched = next((o for o in owners if o["id"] == current_id), None)
        if matched:
            current_name = f"{matched['first_name']} {matched['last_name']}".strip()
    return HubSpotOwnersOut(
        owners=owners,
        current_owner_id=current_id,
        current_owner_name=current_name,
        source=source,
    )


@admin_router.put("/hubspot/owner", response_model=HubSpotOwnerConfigOut)
def admin_set_hubspot_owner(
    payload: SetHubSpotOwnerIn,
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HubSpotOwnerConfigOut:
    """Set or clear the default HubSpot ticket owner for this environment."""
    owner_name: str | None = None
    if payload.owner_id:
        cache_key = f"owners:{settings.environment}"
        cached = _owners_cache.get(cache_key, [])
        matched = next((o for o in cached if o["id"] == payload.owner_id), None)
        if matched:
            owner_name = f"{matched['first_name']} {matched['last_name']}".strip()
    value = {"owner_id": payload.owner_id, "owner_name": owner_name} if payload.owner_id else None
    set_runtime_config(db, CONFIG_HUBSPOT_OWNER, settings.environment, value, updated_by=admin.id)
    db.commit()
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="merchandise.hubspot_owner_set",
        correlation_id=str(admin.id),
        details={"owner_id": payload.owner_id, "owner_name": owner_name},
    )
    cfg = get_runtime_config(db, CONFIG_HUBSPOT_OWNER, settings.environment)
    source = "db" if cfg is not None else ("env" if settings.hubspot_ticket_owner_id else "none")
    return HubSpotOwnerConfigOut(
        owner_id=payload.owner_id,
        owner_name=owner_name,
        source=source,
    )


# --------------------------------------------------------------------------- #
# v2.25.1: Notification config (merchandise_requests.manage)                  #
# --------------------------------------------------------------------------- #

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_RECIPIENTS = 10


def _validate_emails(emails: list[str], field: str) -> None:
    for addr in emails:
        if not _EMAIL_RE.match(addr):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid email in {field}: {addr!r}",
            )


@admin_router.get("/notification-config", response_model=NotificationConfigOut)
def admin_get_notification_config(
    admin: User = Depends(_manage),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NotificationConfigOut:
    """Get notification recipient configuration (flat email list)."""
    cfg = get_runtime_config(db, CONFIG_NOTIFICATION_RECIPIENTS, settings.environment)
    initialized = bool(cfg and cfg.get("initialized"))
    recipients = get_notification_recipients(db, settings)
    return NotificationConfigOut(recipients=recipients, initialized=initialized)


@admin_router.put("/notification-config", response_model=NotificationConfigOut)
def admin_set_notification_config(
    payload: SetNotificationConfigIn,
    admin: User = Depends(_manage),
    _view_as_guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NotificationConfigOut:
    """Set notification recipients (flat list). Max 10, valid email addresses."""
    emails = [e.strip().lower() for e in payload.recipients if e.strip()]
    _validate_emails(emails, "recipients")
    if len(emails) > _MAX_RECIPIENTS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Maximum {_MAX_RECIPIENTS} recipients.",
        )
    value = {"emails": emails, "initialized": True}
    set_runtime_config(db, CONFIG_NOTIFICATION_RECIPIENTS, settings.environment, value, updated_by=admin.id)
    db.commit()
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="merchandise.notification_config_set",
        correlation_id=str(admin.id),
        details={"email_count": len(emails)},
    )
    return NotificationConfigOut(recipients=emails, initialized=True)


# ---------------------------------------------------------------------------
# v2.25.2: Entra directory search for owner / recipient pickers
# ---------------------------------------------------------------------------

def _graph_client():
    from app.integrations.graph.directory_client import GraphDirectoryClient
    return GraphDirectoryClient()


def _person_from_graph(u: dict) -> DirectoryPersonOut:
    return DirectoryPersonOut(
        object_id=u.get("id", ""),
        display_name=u.get("displayName", ""),
        email=(u.get("mail") or "").strip().lower() or None,
        upn=(u.get("userPrincipalName") or "").strip() or None,
        job_title=u.get("jobTitle") or None,
        department=u.get("department") or None,
        has_photo=False,
    )


@admin_router.get("/directory/search", response_model=DirectorySearchOut)
def admin_directory_search(
    q: str = Query("", min_length=0, max_length=100),
    admin: User = Depends(_view),
    settings: Settings = Depends(get_settings),
) -> DirectorySearchOut:
    """Search Entra ID directory for users by name or email (bounded, server-side)."""
    query = q.strip()
    if len(query) < 2:
        return DirectorySearchOut(results=[], query=query)
    try:
        client = _graph_client()
        raw = client.search_users(query, limit=15)
        results = [_person_from_graph(u) for u in raw if u.get("id")]
    except Exception as exc:
        logger.warning("directory search failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Directory search is temporarily unavailable.",
        ) from exc
    return DirectorySearchOut(results=results, query=query)


@admin_router.get("/directory/search-owners", response_model=list[DirectoryOwnerMatchOut])
def admin_directory_search_owners(
    q: str = Query("", min_length=0, max_length=100),
    admin: User = Depends(_view),
    settings: Settings = Depends(get_settings),
) -> list[DirectoryOwnerMatchOut]:
    """Search Entra directory and cross-reference with HubSpot owners."""
    query = q.strip()
    if len(query) < 2:
        return []
    try:
        client = _graph_client()
        raw_users = client.search_users(query, limit=15)
    except Exception as exc:
        logger.warning("directory search failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Directory search is temporarily unavailable.",
        ) from exc

    try:
        hs_owners = list_hubspot_owners(settings)
        owner_by_email = {
            (o.get("email") or "").strip().lower(): o
            for o in hs_owners
            if o.get("email")
        }
    except Exception:  # noqa: BLE001
        owner_by_email = {}

    results: list[DirectoryOwnerMatchOut] = []
    for u in raw_users:
        if not u.get("id"):
            continue
        person = _person_from_graph(u)
        email_lower = (person.email or "").lower()
        hs_owner = owner_by_email.get(email_lower)
        if hs_owner:
            is_active = not hs_owner.get("archived", False)
            match_status = "matched" if is_active else "inactive"
            results.append(DirectoryOwnerMatchOut(
                **person.model_dump(),
                hubspot_owner_id=str(hs_owner.get("id", "")),
                hubspot_owner_active=is_active,
                hubspot_match_status=match_status,
            ))
        else:
            results.append(DirectoryOwnerMatchOut(
                **person.model_dump(),
                hubspot_match_status="no_match",
            ))
    return results


@admin_router.get("/directory/photo/{object_id}")
def admin_directory_photo(
    object_id: str,
    admin: User = Depends(_view),
) -> Response:
    """Proxy a user's Entra profile photo (48x48). Returns 404 if unavailable."""
    if not re.match(r"^[0-9a-f-]{36}$", object_id, re.IGNORECASE):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid object ID.")
    try:
        client = _graph_client()
        photo_bytes = client.get_user_photo(object_id)
    except Exception:  # noqa: BLE001
        photo_bytes = None
    if photo_bytes is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not available.")
    return Response(
        content=photo_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )


# All-Staff group object IDs to exclude from recipient search results (prevents
# accidentally emailing the entire organisation). IDs are tenant-specific —
# populated dynamically via settings or env if needed; hardcoding is avoided.
_ALL_STAFF_DISPLAY_NAMES = frozenset({"all staff", "everyone", "all company", "all users"})


def _group_from_graph(g: dict) -> DirectoryRecipientOut:
    group_types = g.get("groupTypes") or []
    is_unified = "Unified" in group_types
    return DirectoryRecipientOut(
        object_id=g.get("id", ""),
        display_name=g.get("displayName", ""),
        email=(g.get("mail") or "").strip().lower() or None,
        recipient_type="group",
        is_unified=is_unified,
        group_types=group_types,
    )


def _is_all_staff_group(g: dict) -> bool:
    name = (g.get("displayName") or "").strip().lower()
    return name in _ALL_STAFF_DISPLAY_NAMES


@admin_router.get("/directory/search-recipients", response_model=DirectoryRecipientSearchOut)
def admin_directory_search_recipients(
    q: str = Query("", min_length=0, max_length=100),
    admin: User = Depends(_view),
    settings: Settings = Depends(get_settings),
) -> DirectoryRecipientSearchOut:
    """Search Entra directory for both users and mail-enabled groups.

    Requires ``User.Read.All`` (always consented) for user results.
    Requires ``Group.ReadBasic.All`` for group results — if that permission is
    not consented the group search silently returns an empty group list
    rather than raising an error (so user results still work).
    """
    from app.integrations.graph.directory_client import GraphDirectoryClient, GraphPermissionError

    query = q.strip()
    if len(query) < 2:
        return DirectoryRecipientSearchOut(results=[], query=query, group_search_available=True)

    client = GraphDirectoryClient()
    results: list[DirectoryRecipientOut] = []

    # Users (always available)
    try:
        raw_users = client.search_users(query, limit=10)
        for u in raw_users:
            if not u.get("id"):
                continue
            p = _person_from_graph(u)
            results.append(DirectoryRecipientOut(
                object_id=p.object_id,
                display_name=p.display_name,
                email=p.email,
                upn=p.upn,
                recipient_type="person",
                job_title=p.job_title,
                department=p.department,
                has_photo=False,
            ))
    except Exception as exc:  # noqa: BLE001
        logger.warning("directory recipient user search failed: %s", exc)

    # Groups (Group.ReadBasic.All — may not be consented; degrade gracefully)
    group_search_available = True
    try:
        raw_groups = client.search_groups(query, limit=10)
        for g in raw_groups:
            if not g.get("id"):
                continue
            if _is_all_staff_group(g):
                continue
            if not g.get("mailEnabled"):
                continue
            results.append(_group_from_graph(g))
    except GraphPermissionError:
        group_search_available = False
        logger.info("Group.ReadBasic.All not consented — group search skipped for this tenant")
    except Exception as exc:  # noqa: BLE001
        logger.warning("directory group search failed: %s", exc)

    return DirectoryRecipientSearchOut(
        results=results,
        query=query,
        group_search_available=group_search_available,
    )
