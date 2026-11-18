"""
Branded Merchandise catalogue (v2.20.0).

* `admin_router` (/admin/merchandise-catalogue) - Management → Merchandise
  Catalogue. Reads need merchandise_catalogue.view or .manage; every write
  needs .manage for the REAL signed-in actor and is refused during View-As.
  Holding these keys never grants a customer relationship or any right to
  submit a request.

* `image_router` (/merchandise/catalogue/images/{id}) - the ONLY way product
  photographs and size guides leave the private merchandise image store:
  - catalogue Management (real actor holds .view/.manage): any image, drafts
    included (preview);
  - otherwise the (View-As-aware) identity must be eligible for Merchandise
    Requests and the image's product must be PUBLISHED. Anything else is a
    404, indistinguishable from a missing image.
  The URL carries a content-hash version (?v=), so the response is cacheable
  privately; a replaced image gets a new hash and therefore a new URL.

Storage failure handling mirrors client documents (no metadata may point at a
missing object): the blob is written first, the row committed second (the new
blob is removed if the commit fails); a replaced/removed object is deleted only
after its commit, and a failed post-commit delete only leaves an unreferenced
object, which is logged for cleanup.
"""

import hashlib
import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import (
    get_active_view_as_session,
    get_client_service_permissions,
    get_current_user,
    get_scope,
    require_any_permission,
    require_no_active_view_as,
    require_permission,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.merchandise_catalogue import (
    IMAGE_KIND_PHOTO,
    IMAGE_KIND_SIZE_GUIDE,
    PRODUCT_ARCHIVED,
    PRODUCT_DRAFT,
    PRODUCT_PUBLISHED,
    PRODUCT_STATUSES,
    PRODUCT_UNPUBLISHED,
    MerchandiseProduct,
    MerchandiseProductImage,
    MerchandiseVariant,
)
from app.models.rbac import PERM_MERCHANDISE_CATALOGUE_MANAGE, PERM_MERCHANDISE_CATALOGUE_VIEW
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.schemas.merchandise_catalogue import (
    AdminProductOut,
    AdminProductPage,
    CatalogueProductOut,
    ImageOrderIn,
    ImageUpdateIn,
    ProductCreateIn,
    ProductFieldsIn,
    StatusChangeIn,
    VariantsIn,
)
from app.services.audit import record_audit_event
from app.services.client_services import merchandise_eligible_client_ids
from app.services.content_storage import get_merchandise_image_storage
from app.services.image_sniff import (
    MERCHANDISE_IMAGE_CONTENT_TYPES,
    extension_for_content_type,
    image_dimensions,
    sniff_image_content_type,
)
from app.services.merchandise_products import (
    CatalogueValidationError,
    admin_product,
    admin_summaries,
    clean_colours,
    clean_measurement_fields,
    clean_measurements,
    clean_sizes,
    clean_variants,
    customer_products,
    publish_blockers,
    variants_in_use,
)
from app.services.permissions import PermissionSet, compute_permissions
from app.services.scope import Scope, compute_scope

logger = logging.getLogger(__name__)

admin_router = APIRouter(prefix="/admin/merchandise-catalogue", tags=["admin", "client-services"])
image_router = APIRouter(prefix="/merchandise/catalogue", tags=["client-services"])

_view = require_any_permission(PERM_MERCHANDISE_CATALOGUE_VIEW, PERM_MERCHANDISE_CATALOGUE_MANAGE)
_manage = require_permission(PERM_MERCHANDISE_CATALOGUE_MANAGE)
_NOT_FOUND = "Product not found"
_MAX_PHOTOS = 12
_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _require_enabled(settings: Settings) -> None:
    if not settings.merchandise_requests_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _now() -> datetime:
    return datetime.now(UTC)


def _get_product(db: Session, product_id: uuid.UUID) -> MerchandiseProduct:
    product = db.query(MerchandiseProduct).filter(MerchandiseProduct.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return product


def _editable(product: MerchandiseProduct) -> None:
    if product.status == PRODUCT_ARCHIVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived products cannot be changed. Restore the product first.",
        )


def _invalid(exc: CatalogueValidationError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


def _audit(db: Session, actor: User, action: str, product: MerchandiseProduct, **details) -> None:
    record_audit_event(
        db,
        actor_user_id=actor.id,
        action=action,
        correlation_id=str(product.id),
        target_type="merchandise_product",
        target_id=str(product.id),
        details={"name": product.name, "status": product.status, **details},
        commit=False,
    )


def _apply_fields(db: Session, product: MerchandiseProduct, payload: ProductFieldsIn) -> list[str]:
    """Validate the merged configuration, then apply it. Returns the changed
    field names. Nothing is written when validation fails."""
    data = payload.model_dump(exclude_unset=True)
    try:
        sizes = clean_sizes(data["sizes"]) if "sizes" in data else list(product.sizes or [])
        colours = clean_colours(data["colours"]) if "colours" in data else list(product.colours or [])
        fields = (
            clean_measurement_fields(data["measurement_fields"])
            if "measurement_fields" in data
            else list(product.measurement_fields or [])
        )
        raw_measurements = data["measurements"] if "measurements" in data else dict(product.measurements or {})
        if "measurements" not in data:
            # Keep existing values that still fit the (possibly edited) options;
            # an explicit measurements payload is validated strictly.
            allowed = set(sizes) if sizes else {""}
            raw_measurements = {
                row: {k: v for k, v in vals.items() if k in fields}
                for row, vals in raw_measurements.items()
                if row in allowed
            }
        measurements = clean_measurements(raw_measurements, sizes=sizes, fields=fields)
    except CatalogueValidationError as exc:
        raise _invalid(exc) from None

    # Options still used by variants cannot be removed out from under them.
    variants = db.query(MerchandiseVariant).filter(MerchandiseVariant.product_id == product.id).all()
    colour_names = {c["name"] for c in colours}
    for v in variants:
        if (v.size and v.size not in sizes) or (not sizes and v.size):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Size '{v.size or '(none)'}' is still used by a variant. Update the variants first.",
            )
        if (v.colour and v.colour not in colour_names) or (not colours and v.colour):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Colour '{v.colour}' is still used by a variant. Update the variants first.",
            )
        if (sizes and not v.size) or (colours and not v.colour):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Adding a size or colour option changes every variant. Update the variants first.",
            )

    changed: list[str] = []
    for key, value in (
        ("sizes", sizes),
        ("colours", colours),
        ("measurement_fields", fields),
        ("measurements", measurements),
    ):
        if value != (getattr(product, key) or ([] if key != "measurements" else {})):
            setattr(product, key, value)
            changed.append(key)
    for key in ("name", "product_type", "description", "sku", "size_note", "is_available", "display_order"):
        if key in data:
            value = data[key]
            if isinstance(value, str):
                value = value.strip() or None
                if key in ("name", "product_type") and value is None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{key} is required"
                    )
            if getattr(product, key) != value:
                setattr(product, key, value)
                changed.append(key)
    if product.status == PRODUCT_PUBLISHED:
        blockers = publish_blockers(product, variants)
        if blockers:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A published product must stay requestable: " + " ".join(blockers),
            )
    return changed


# --------------------------------------------------------------------------- #
# Management: products                                                        #
# --------------------------------------------------------------------------- #
@admin_router.get("/products", response_model=AdminProductPage)
def list_products(
    q: str | None = Query(default=None, max_length=120),
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _actor: User = Depends(_view),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductPage:
    _require_enabled(settings)
    query = db.query(MerchandiseProduct)
    if status_filter:
        if status_filter not in PRODUCT_STATUSES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown status")
        query = query.filter(MerchandiseProduct.status == status_filter)
    elif not include_archived:
        query = query.filter(MerchandiseProduct.status != PRODUCT_ARCHIVED)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                MerchandiseProduct.name.ilike(like),
                MerchandiseProduct.product_type.ilike(like),
                MerchandiseProduct.sku.ilike(like),
            )
        )
    total = query.count()
    rows = (
        query.order_by(MerchandiseProduct.display_order, MerchandiseProduct.name, MerchandiseProduct.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return AdminProductPage(items=admin_summaries(db, rows), total=total, page=page, page_size=page_size)


@admin_router.get("/preview", response_model=list[CatalogueProductOut])
def preview_catalogue(
    product_id: uuid.UUID | None = Query(default=None),
    _actor: User = Depends(_view),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[CatalogueProductOut]:
    """The customer projection of every non-archived product (drafts included)
    or of one product - for Management preview only. Never creates anything."""
    _require_enabled(settings)
    products = customer_products(db, include_unpublished=True)
    if product_id is not None:
        products = [p for p in products if p.id == product_id]
        if not products:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return products


@admin_router.get("/products/{product_id}", response_model=AdminProductOut)
def get_product(
    product_id: uuid.UUID,
    _actor: User = Depends(_view),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    _require_enabled(settings)
    return admin_product(db, _get_product(db, product_id))


@admin_router.post("/products", response_model=AdminProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreateIn,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    _require_enabled(settings)
    product = MerchandiseProduct(
        name=payload.name.strip(),
        product_type=payload.product_type.strip(),
        status=PRODUCT_DRAFT,
        is_available=True,
        display_order=0,
        sizes=[],
        colours=[],
        measurement_fields=[],
        measurements={},
        created_by_user_id=actor.id,
    )
    db.add(product)
    db.flush()
    _apply_fields(db, product, payload)
    _audit(db, actor, "merchandise_product.created", product)
    db.commit()
    db.refresh(product)
    return admin_product(db, product)


@admin_router.patch("/products/{product_id}", response_model=AdminProductOut)
def update_product(
    product_id: uuid.UUID,
    payload: ProductFieldsIn,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    _require_enabled(settings)
    product = _get_product(db, product_id)
    _editable(product)
    try:
        changed = _apply_fields(db, product, payload)
    except HTTPException:
        db.rollback()
        raise
    if changed:
        product.updated_by_user_id = actor.id
        _audit(db, actor, "merchandise_product.updated", product, fields=changed)
        db.commit()
        db.refresh(product)
    return admin_product(db, product)


@admin_router.put("/products/{product_id}/variants", response_model=AdminProductOut)
def replace_variants(
    product_id: uuid.UUID,
    payload: VariantsIn,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    """Replace the product's variant set in one transaction. Existing variants
    are matched by id (kept stable, so historic requests keep pointing at
    them); a variant referenced by a request cannot be removed - mark it
    unavailable instead."""
    _require_enabled(settings)
    product = _get_product(db, product_id)
    _editable(product)
    try:
        wanted = clean_variants(
            payload.variants,
            sizes=list(product.sizes or []),
            colours=list(product.colours or []),
            fields=list(product.measurement_fields or []),
        )
    except CatalogueValidationError as exc:
        raise _invalid(exc) from None
    existing = {v.id: v for v in db.query(MerchandiseVariant).filter(MerchandiseVariant.product_id == product.id)}
    keep_ids = {v.id for v in wanted if v.id is not None}
    unknown = keep_ids - set(existing)
    if unknown:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown variant id.")
    removed = [v for vid, v in existing.items() if vid not in keep_ids]
    blocked = variants_in_use(db, [v.id for v in removed])
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A variant that has been requested cannot be removed. Mark it unavailable instead.",
        )
    for v in removed:
        db.delete(v)
    db.flush()  # free (size, colour) combinations before re-using them
    for order, item in enumerate(wanted):
        row = existing.get(item.id) if item.id else None
        if row is None:
            row = MerchandiseVariant(product_id=product.id)
            db.add(row)
        if (row.size, row.colour) != (item.size, item.colour) and row.id in variants_in_use(db, [row.id]):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A requested variant's size and colour cannot be changed. Add a new variant instead.",
            )
        row.size, row.colour = item.size, item.colour
        row.is_available, row.sku, row.measurements = item.is_available, item.sku, item.measurements
        row.display_order = order
    db.flush()
    variants = db.query(MerchandiseVariant).filter(MerchandiseVariant.product_id == product.id).all()
    if product.status == PRODUCT_PUBLISHED:
        blockers = publish_blockers(product, variants)
        if blockers:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A published product must stay requestable: " + " ".join(blockers),
            )
    product.updated_by_user_id = actor.id
    product.updated_at = _now()
    _audit(
        db,
        actor,
        "merchandise_product.variants_updated",
        product,
        variants=len(variants),
        available=sum(1 for v in variants if v.is_available),
        removed=len(removed),
    )
    db.commit()
    db.refresh(product)
    return admin_product(db, product)


_TRANSITIONS = {
    "publish": ((PRODUCT_DRAFT, PRODUCT_UNPUBLISHED), PRODUCT_PUBLISHED),
    "unpublish": ((PRODUCT_PUBLISHED,), PRODUCT_UNPUBLISHED),
    "archive": ((PRODUCT_DRAFT, PRODUCT_PUBLISHED, PRODUCT_UNPUBLISHED), PRODUCT_ARCHIVED),
    "restore": ((PRODUCT_ARCHIVED,), PRODUCT_UNPUBLISHED),
}
_STATUS_AUDIT_ACTIONS = {
    "publish": "merchandise_product.published",
    "unpublish": "merchandise_product.unpublished",
    "archive": "merchandise_product.archived",
    "restore": "merchandise_product.restored",
}


@admin_router.post("/products/{product_id}/status", response_model=AdminProductOut)
def change_status(
    product_id: uuid.UUID,
    payload: StatusChangeIn,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    """Publish / unpublish / archive / restore. Never deletes the product, its
    variants, images or any request that references it."""
    _require_enabled(settings)
    product = _get_product(db, product_id)
    allowed_from, target = _TRANSITIONS[payload.action]
    if product.status not in allowed_from:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A {product.status.lower()} product cannot be {payload.action}ed.",
        )
    if target == PRODUCT_PUBLISHED:
        variants = db.query(MerchandiseVariant).filter(MerchandiseVariant.product_id == product.id).all()
        blockers = publish_blockers(product, variants)
        if blockers:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This product cannot be published yet: " + " ".join(blockers),
            )
        product.published_at = _now()
    if target == PRODUCT_ARCHIVED:
        product.archived_at = _now()
    if payload.action == "restore":
        product.archived_at = None
    previous = product.status
    product.status = target
    product.updated_by_user_id = actor.id
    _audit(db, actor, _STATUS_AUDIT_ACTIONS[payload.action], product, previous=previous)
    db.commit()
    db.refresh(product)
    return admin_product(db, product)


# --------------------------------------------------------------------------- #
# Management: images                                                          #
# --------------------------------------------------------------------------- #
async def _read_validated_image(file: UploadFile, settings: Settings) -> tuple[bytes, str, int, int]:
    limit = settings.merchandise_image_max_bytes
    body = await file.read(limit + 1)
    if len(body) > limit:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"The image exceeds the {limit // (1024 * 1024)} MB limit.",
        )
    if not body:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file is empty.")
    name = (file.filename or "").lower()
    ext = name[name.rfind(".") :] if "." in name else ""
    content_type = sniff_image_content_type(body)
    if (
        content_type not in MERCHANDISE_IMAGE_CONTENT_TYPES
        or ext not in _ALLOWED_EXTENSIONS
        or (file.content_type and file.content_type.lower() not in MERCHANDISE_IMAGE_CONTENT_TYPES | {"image/jpg"})
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only JPEG, PNG and WebP images are accepted."
        )
    dims = image_dimensions(body)
    if dims is None or min(dims) < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="The image file is damaged or incomplete."
        )
    max_dim = settings.merchandise_image_max_dimension
    if max(dims) > max_dim:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"The image is {dims[0]} x {dims[1]} px; the maximum is {max_dim} px on each side.",
        )
    return body, content_type, dims[0], dims[1]


def _store_new_object(body: bytes, content_type: str, settings: Settings) -> str:
    name = f"{uuid.uuid4().hex}{extension_for_content_type(content_type)}"
    try:
        get_merchandise_image_storage(settings).write(name, body)
    except Exception:
        logger.exception("merchandise image write failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The image could not be stored right now. Please try again.",
        ) from None
    return name


def _delete_object_after_commit(name: str, settings: Settings, product_id: uuid.UUID) -> None:
    try:
        get_merchandise_image_storage(settings).delete(name)
    except Exception:  # an unreferenced object, never a broken image
        logger.exception("merchandise image cleanup failed (product %s, object %s)", product_id, name)


def _commit_or_remove(db: Session, name: str, settings: Settings) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        _delete_object_after_commit(name, settings, uuid.UUID(int=0))
        raise


def _get_image(db: Session, product: MerchandiseProduct, image_id: uuid.UUID) -> MerchandiseProductImage:
    img = (
        db.query(MerchandiseProductImage)
        .filter(MerchandiseProductImage.id == image_id, MerchandiseProductImage.product_id == product.id)
        .first()
    )
    if img is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    return img


@admin_router.post("/products/{product_id}/images", response_model=AdminProductOut, status_code=201)
async def add_image(
    product_id: uuid.UUID,
    file: UploadFile = File(...),
    kind: str = Form(default=IMAGE_KIND_PHOTO),
    alt_text: str | None = Form(default=None, max_length=200),
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    """Add a photograph, or set the size-guide image (one per product - a new
    size guide replaces the previous one)."""
    _require_enabled(settings)
    if kind not in (IMAGE_KIND_PHOTO, IMAGE_KIND_SIZE_GUIDE):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown image kind")
    product = _get_product(db, product_id)
    _editable(product)
    images = db.query(MerchandiseProductImage).filter(MerchandiseProductImage.product_id == product.id).all()
    photos = [i for i in images if i.kind == IMAGE_KIND_PHOTO]
    if kind == IMAGE_KIND_PHOTO and len(photos) >= _MAX_PHOTOS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=f"A product can have at most {_MAX_PHOTOS} photographs."
        )
    body, content_type, width, height = await _read_validated_image(file, settings)
    name = _store_new_object(body, content_type, settings)
    old_guides = [i for i in images if i.kind == IMAGE_KIND_SIZE_GUIDE] if kind == IMAGE_KIND_SIZE_GUIDE else []
    for old in old_guides:
        db.delete(old)
    img = MerchandiseProductImage(
        product_id=product.id,
        kind=kind,
        storage_object_name=name,
        content_type=content_type,
        size_bytes=len(body),
        width=width,
        height=height,
        sha256=hashlib.sha256(body).hexdigest(),
        alt_text=(alt_text or "").strip() or None,
        display_order=(max((p.display_order for p in photos), default=-1) + 1) if kind == IMAGE_KIND_PHOTO else 0,
        uploaded_by_user_id=actor.id,
    )
    db.add(img)
    product.updated_by_user_id, product.updated_at = actor.id, _now()
    _audit(db, actor, "merchandise_product.image_added", product, kind=kind, sha256=img.sha256, size=len(body))
    _commit_or_remove(db, name, settings)
    for old in old_guides:
        _delete_object_after_commit(old.storage_object_name, settings, product.id)
    db.refresh(product)
    return admin_product(db, product)


@admin_router.put("/products/{product_id}/images/{image_id}/file", response_model=AdminProductOut)
async def replace_image(
    product_id: uuid.UUID,
    image_id: uuid.UUID,
    file: UploadFile = File(...),
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    _require_enabled(settings)
    product = _get_product(db, product_id)
    _editable(product)
    img = _get_image(db, product, image_id)
    body, content_type, width, height = await _read_validated_image(file, settings)
    name = _store_new_object(body, content_type, settings)
    old_name = img.storage_object_name
    img.storage_object_name, img.content_type, img.size_bytes = name, content_type, len(body)
    img.width, img.height, img.sha256 = width, height, hashlib.sha256(body).hexdigest()
    product.updated_by_user_id, product.updated_at = actor.id, _now()
    _audit(db, actor, "merchandise_product.image_replaced", product, image_id=str(img.id), sha256=img.sha256)
    _commit_or_remove(db, name, settings)
    _delete_object_after_commit(old_name, settings, product.id)
    db.refresh(product)
    return admin_product(db, product)


@admin_router.patch("/products/{product_id}/images/{image_id}", response_model=AdminProductOut)
def update_image(
    product_id: uuid.UUID,
    image_id: uuid.UUID,
    payload: ImageUpdateIn,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    _require_enabled(settings)
    product = _get_product(db, product_id)
    _editable(product)
    img = _get_image(db, product, image_id)
    img.alt_text = (payload.alt_text or "").strip() or None
    product.updated_by_user_id, product.updated_at = actor.id, _now()
    db.commit()
    db.refresh(product)
    return admin_product(db, product)


@admin_router.put("/products/{product_id}/images-order", response_model=AdminProductOut)
def reorder_images(
    product_id: uuid.UUID,
    payload: ImageOrderIn,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    """Set the photograph order; the first photograph is the primary image."""
    _require_enabled(settings)
    product = _get_product(db, product_id)
    _editable(product)
    photos = {
        i.id: i
        for i in db.query(MerchandiseProductImage).filter(
            MerchandiseProductImage.product_id == product.id, MerchandiseProductImage.kind == IMAGE_KIND_PHOTO
        )
    }
    if set(payload.image_ids) != set(photos) or len(payload.image_ids) != len(photos):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The photographs changed while you were reordering. Reload and try again.",
        )
    for order, image_id in enumerate(payload.image_ids):
        photos[image_id].display_order = order
    product.updated_by_user_id, product.updated_at = actor.id, _now()
    _audit(db, actor, "merchandise_product.images_reordered", product, primary=str(payload.image_ids[0]))
    db.commit()
    db.refresh(product)
    return admin_product(db, product)


@admin_router.delete("/products/{product_id}/images/{image_id}", response_model=AdminProductOut)
def remove_image(
    product_id: uuid.UUID,
    image_id: uuid.UUID,
    actor: User = Depends(_manage),
    _guard: None = Depends(require_no_active_view_as),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminProductOut:
    _require_enabled(settings)
    product = _get_product(db, product_id)
    _editable(product)
    img = _get_image(db, product, image_id)
    name, kind = img.storage_object_name, img.kind
    db.delete(img)
    product.updated_by_user_id, product.updated_at = actor.id, _now()
    _audit(db, actor, "merchandise_product.image_removed", product, kind=kind, image_id=str(image_id))
    db.commit()
    _delete_object_after_commit(name, settings, product.id)
    db.refresh(product)
    return admin_product(db, product)


# --------------------------------------------------------------------------- #
# Image delivery (customers + Management preview)                             #
# --------------------------------------------------------------------------- #
@image_router.get("/images/{image_id}")
def read_image(
    image_id: uuid.UUID,
    actor: User = Depends(get_current_user),
    view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    effective_scope: Scope = Depends(get_scope),
    effective_permissions: PermissionSet = Depends(get_client_service_permissions),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _require_enabled(settings)
    not_found = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    row = (
        db.query(MerchandiseProductImage, MerchandiseProduct.status)
        .join(MerchandiseProduct, MerchandiseProduct.id == MerchandiseProductImage.product_id)
        .filter(MerchandiseProductImage.id == image_id)
        .first()
    )
    if row is None:
        raise not_found
    img, product_status = row
    manager = compute_permissions(db, actor, settings=settings).has_any(
        (PERM_MERCHANDISE_CATALOGUE_VIEW, PERM_MERCHANDISE_CATALOGUE_MANAGE)
    )
    if not manager:
        if product_status != PRODUCT_PUBLISHED:
            raise not_found
        if view_as is not None:
            eligible = merchandise_eligible_client_ids(db, effective_scope, effective_permissions, settings)
        else:
            eligible = merchandise_eligible_client_ids(
                db,
                compute_scope(db, actor, settings=settings),
                compute_permissions(db, actor, settings=settings),
                settings,
            )
        if not eligible:
            raise not_found
    body = get_merchandise_image_storage(settings).read(img.storage_object_name)
    if body is None:
        logger.error("merchandise image %s: stored object missing", img.id)
        raise not_found
    return Response(
        content=body,
        media_type=img.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            # The URL is content-versioned (?v=sha), so a private cache is safe;
            # never a shared/CDN cache - the response is authorization-checked.
            "Cache-Control": "private, max-age=86400",
            "Content-Security-Policy": "sandbox",
        },
    )
