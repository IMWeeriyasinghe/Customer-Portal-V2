"""
Branded Merchandise catalogue rules (v2.20.0) - one place for everything the
Management API, the customer catalogue and the request endpoint must agree on:

- option/measurement validation (centimetres, values only where Management
  entered them - nothing is ever filled in or invented);
- variant validation (each combination uses only the product's own sizes and
  colours, no duplicates, sized products need a size, coloured products a
  colour);
- publish readiness (a product must be requestable - at least one available
  variant - unless it is explicitly marked unavailable);
- the customer projection (published products only, no SKUs);
- request-time resolution (product published + available, variant belongs to
  it and is available - re-checked at submission, so a change between page
  load and submit is refused with a clear message) and the immutable snapshot
  stored on the request.
"""

import math
import uuid
from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.merchandise_catalogue import (
    IMAGE_KIND_PHOTO,
    IMAGE_KIND_SIZE_GUIDE,
    PRODUCT_ARCHIVED,
    PRODUCT_PUBLISHED,
    MerchandiseProduct,
    MerchandiseProductImage,
    MerchandiseVariant,
)
from app.models.merchandise_request import MerchandiseRequest
from app.schemas.merchandise_catalogue import (
    MEASUREMENT_MAX_CM,
    MEASUREMENT_MIN_CM,
    AdminProductOut,
    AdminProductSummaryOut,
    CatalogueProductOut,
    ColourOut,
    ProductImageOut,
    VariantIn,
    VariantOut,
)

IMAGE_URL_PREFIX = "/api/v1/merchandise/catalogue/images/"
UNSIZED_KEY = ""


class CatalogueValidationError(ValueError):
    """A product/variant configuration Management must correct (422)."""


class CatalogueUnavailable(Exception):
    """The requested product/variant cannot be requested right now (409)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# --------------------------------------------------------------------------- #
# Validation                                                                  #
# --------------------------------------------------------------------------- #
def _clean_unique(values: list[str], what: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        value = " ".join(raw.split())
        if not value:
            raise CatalogueValidationError(f"{what} cannot be blank.")
        if value.casefold() in seen:
            raise CatalogueValidationError(f"{what} '{value}' is listed twice.")
        seen.add(value.casefold())
        out.append(value)
    return out


def clean_sizes(sizes: list[str]) -> list[str]:
    for s in sizes:
        if len(s.strip()) > 40:
            raise CatalogueValidationError("A size can be at most 40 characters.")
    return _clean_unique(sizes, "Size")


def clean_colours(colours: list[dict]) -> list[dict]:
    names = _clean_unique([c["name"] for c in colours], "Colour")
    return [
        {"name": n, "hex": (c.get("hex") or None) and c["hex"].upper()}
        for n, c in zip(names, colours, strict=True)
    ]


def clean_measurement_fields(fields: list[str]) -> list[str]:
    for f in fields:
        if len(f.strip()) > 60:
            raise CatalogueValidationError("A measurement name can be at most 60 characters.")
    return _clean_unique(fields, "Measurement")


def _clean_values(values: dict[str, float], fields: list[str], where: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for label, value in values.items():
        if label not in fields:
            raise CatalogueValidationError(f"'{label}' ({where}) is not one of this product's measurements.")
        if value is None:
            continue
        if not math.isfinite(value) or not (MEASUREMENT_MIN_CM <= value <= MEASUREMENT_MAX_CM):
            raise CatalogueValidationError(
                f"{label} ({where}) must be between {MEASUREMENT_MIN_CM} and {MEASUREMENT_MAX_CM} cm."
            )
        out[label] = round(float(value), 1)
    return out


def clean_measurements(
    measurements: dict[str, dict[str, float]], *, sizes: list[str], fields: list[str]
) -> dict[str, dict[str, float]]:
    """Size rows must name one of the product's sizes ("" for an unsized
    product); empty rows are dropped rather than stored as fake values."""
    allowed_rows = set(sizes) if sizes else {UNSIZED_KEY}
    out: dict[str, dict[str, float]] = {}
    for row, values in measurements.items():
        if row not in allowed_rows:
            label = f"size '{row}'" if row else "the unsized row"
            raise CatalogueValidationError(
                f"Measurements were entered for {label}, which this product does not offer."
            )
        cleaned = _clean_values(values, fields, f"size {row}" if row else "product")
        if cleaned:
            out[row] = cleaned
    return out


def clean_variants(
    variants: list[VariantIn], *, sizes: list[str], colours: list[dict], fields: list[str]
) -> list[VariantIn]:
    colour_names = [c["name"] for c in colours]
    seen: set[tuple[str, str]] = set()
    for v in variants:
        v.size, v.colour = v.size.strip(), v.colour.strip()
        if sizes and v.size not in sizes:
            raise CatalogueValidationError(
                f"Choose one of this product's sizes for every variant ('{v.size or 'none'}' is not offered)."
            )
        if not sizes and v.size:
            raise CatalogueValidationError("This product has no sizes, so a variant cannot have one.")
        if colour_names and v.colour not in colour_names:
            raise CatalogueValidationError(
                f"Choose one of this product's colours for every variant ('{v.colour or 'none'}' is not offered)."
            )
        if not colour_names and v.colour:
            raise CatalogueValidationError("This product has no colours, so a variant cannot have one.")
        combo = (v.size.casefold(), v.colour.casefold())
        if combo in seen:
            raise CatalogueValidationError(f"The variant {variant_label(v.size, v.colour)} is listed twice.")
        seen.add(combo)
        v.sku = (v.sku or "").strip() or None
        if v.measurements:
            v.measurements = (
                _clean_values(v.measurements, fields, f"variant {variant_label(v.size, v.colour)}") or None
            )
    return variants


def variant_label(size: str, colour: str) -> str:
    return " / ".join(p for p in (size, colour) if p) or "Standard"


def publish_blockers(product: MerchandiseProduct, variants: list[MerchandiseVariant]) -> list[str]:
    """Why the product cannot be published; [] when it can. A product with no
    requestable variant may still be published if Management explicitly marks
    the whole product unavailable (customers then see it, but cannot request it)."""
    blockers: list[str] = []
    if not (product.name or "").strip():
        blockers.append("Enter a product name.")
    if not (product.product_type or "").strip():
        blockers.append("Enter a product type.")
    if product.is_available:
        if not variants:
            blockers.append("Add at least one variant (use a single Standard variant if there are no options).")
        elif not any(v.is_available for v in variants):
            blockers.append("Mark at least one variant available, or mark the whole product unavailable.")
    return blockers


# --------------------------------------------------------------------------- #
# Queries / projections                                                       #
# --------------------------------------------------------------------------- #
def _variants(db: Session, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[MerchandiseVariant]]:
    out: dict[uuid.UUID, list[MerchandiseVariant]] = {pid: [] for pid in product_ids}
    if not product_ids:
        return out
    rows = (
        db.query(MerchandiseVariant)
        .filter(MerchandiseVariant.product_id.in_(product_ids))
        .order_by(MerchandiseVariant.display_order, MerchandiseVariant.size, MerchandiseVariant.colour)
        .all()
    )
    for v in rows:
        out[v.product_id].append(v)
    return out


def _images(db: Session, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[MerchandiseProductImage]]:
    out: dict[uuid.UUID, list[MerchandiseProductImage]] = {pid: [] for pid in product_ids}
    if not product_ids:
        return out
    rows = (
        db.query(MerchandiseProductImage)
        .filter(MerchandiseProductImage.product_id.in_(product_ids))
        .order_by(MerchandiseProductImage.display_order, MerchandiseProductImage.created_at)
        .all()
    )
    for i in rows:
        out[i.product_id].append(i)
    return out


def image_out(img: MerchandiseProductImage) -> ProductImageOut:
    return ProductImageOut(
        id=img.id,
        kind=img.kind,
        url=f"{IMAGE_URL_PREFIX}{img.id}?v={img.sha256[:12]}",
        alt_text=img.alt_text,
        width=img.width,
        height=img.height,
        size_bytes=img.size_bytes,
        display_order=img.display_order,
    )


def variants_in_use(db: Session, variant_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not variant_ids:
        return set()
    return {
        r[0]
        for r in db.query(MerchandiseRequest.variant_id)
        .filter(MerchandiseRequest.variant_id.in_(variant_ids))
        .distinct()
        .all()
    }


def _catalogue_fields(
    product: MerchandiseProduct,
    variants: list[MerchandiseVariant],
    images: list[MerchandiseProductImage],
    in_use: set[uuid.UUID] | None = None,
) -> dict:
    photos = [image_out(i) for i in images if i.kind == IMAGE_KIND_PHOTO]
    guide = next((image_out(i) for i in images if i.kind == IMAGE_KIND_SIZE_GUIDE), None)
    return {
        "id": product.id,
        "name": product.name,
        "product_type": product.product_type,
        "description": product.description,
        "status": product.status,
        "is_available": bool(product.is_available),
        "sizes": list(product.sizes or []),
        "colours": [ColourOut(**c) for c in (product.colours or [])],
        "measurement_fields": list(product.measurement_fields or []),
        "measurements": dict(product.measurements or {}),
        "size_note": product.size_note,
        "images": photos,
        "size_guide": guide,
        "variants": [
            VariantOut(
                id=v.id,
                size=v.size,
                colour=v.colour,
                is_available=bool(v.is_available),
                sku=v.sku if in_use is not None else None,
                measurements=v.measurements or None,
                in_use=v.id in (in_use or set()),
            )
            for v in variants
        ],
    }


def customer_products(db: Session, *, include_unpublished: bool = False) -> list[CatalogueProductOut]:
    """Published products in display order (customers). `include_unpublished`
    is for the Management preview only: every non-archived product, drafts
    included, exactly as a customer would see it once published."""
    query = db.query(MerchandiseProduct)
    if include_unpublished:
        query = query.filter(MerchandiseProduct.status != PRODUCT_ARCHIVED)
    else:
        query = query.filter(MerchandiseProduct.status == PRODUCT_PUBLISHED)
    products = query.order_by(MerchandiseProduct.display_order, MerchandiseProduct.name).all()
    ids = [p.id for p in products]
    variants, images = _variants(db, ids), _images(db, ids)
    return [CatalogueProductOut(**_catalogue_fields(p, variants[p.id], images[p.id])) for p in products]


def admin_product(db: Session, product: MerchandiseProduct) -> AdminProductOut:
    variants = _variants(db, [product.id])[product.id]
    images = _images(db, [product.id])[product.id]
    in_use = variants_in_use(db, [v.id for v in variants])
    request_count = (
        db.query(func.count(MerchandiseRequest.id)).filter(MerchandiseRequest.product_id == product.id).scalar()
        or 0
    )
    return AdminProductOut(
        **_catalogue_fields(product, variants, images, in_use),
        sku=product.sku,
        display_order=product.display_order,
        created_at=product.created_at,
        updated_at=product.updated_at,
        published_at=product.published_at,
        archived_at=product.archived_at,
        request_count=request_count,
        publish_blockers=publish_blockers(product, variants),
    )


def admin_summaries(db: Session, products: list[MerchandiseProduct]) -> list[AdminProductSummaryOut]:
    ids = [p.id for p in products]
    variants, images = _variants(db, ids), _images(db, ids)
    out = []
    for p in products:
        photo = next((i for i in images[p.id] if i.kind == IMAGE_KIND_PHOTO), None)
        vs = variants[p.id]
        out.append(
            AdminProductSummaryOut(
                id=p.id,
                name=p.name,
                product_type=p.product_type,
                status=p.status,
                is_available=bool(p.is_available),
                primary_image=image_out(photo) if photo else None,
                variant_count=len(vs),
                available_variant_count=sum(1 for v in vs if v.is_available),
                display_order=p.display_order,
                updated_at=p.updated_at,
            )
        )
    return out


# --------------------------------------------------------------------------- #
# Request-time resolution + snapshot                                          #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ResolvedSelection:
    product: MerchandiseProduct
    variant: MerchandiseVariant


def resolve_selection(db: Session, product_id: uuid.UUID, variant_id: uuid.UUID) -> ResolvedSelection:
    """Re-validated at submission time, never trusted from the page."""
    product = db.query(MerchandiseProduct).filter(MerchandiseProduct.id == product_id).first()
    if product is None or product.status != PRODUCT_PUBLISHED:
        raise CatalogueUnavailable(
            "This product is no longer offered. Choose another product, or use Other / Custom Request."
        )
    if not product.is_available:
        raise CatalogueUnavailable(
            f"{product.name} is currently unavailable. Choose another product, or use Other / Custom Request."
        )
    variant = (
        db.query(MerchandiseVariant)
        .filter(MerchandiseVariant.id == variant_id, MerchandiseVariant.product_id == product.id)
        .first()
    )
    if variant is None:
        raise CatalogueUnavailable(f"Choose one of the options offered for {product.name}.")
    if not variant.is_available:
        raise CatalogueUnavailable(
            f"{product.name} ({variant_label(variant.size, variant.colour)}) is currently unavailable. "
            "Choose another option."
        )
    return ResolvedSelection(product, variant)


def selection_snapshot(sel: ResolvedSelection, db: Session | None = None) -> dict:
    """What was requested, frozen at submission (plain JSON).

    Passing ``db`` captures the primary photo URL so My Requests and admin
    views can display the image without an extra query at read time.
    """
    p, v = sel.product, sel.variant
    measured = dict((p.measurements or {}).get(v.size or UNSIZED_KEY, {}))
    measured.update(v.measurements or {})
    snap: dict = {
        "product_name": p.name,
        "product_type": p.product_type,
        "product_sku": p.sku,
        "variant_label": variant_label(v.size, v.colour),
        "size": v.size or None,
        "colour": v.colour or None,
        "variant_sku": v.sku,
        "measurements_cm": measured,
    }
    if db is not None:
        primary = (
            db.query(MerchandiseProductImage)
            .filter(
                MerchandiseProductImage.product_id == p.id,
                MerchandiseProductImage.kind == IMAGE_KIND_PHOTO,
            )
            .order_by(MerchandiseProductImage.display_order, MerchandiseProductImage.created_at)
            .first()
        )
        if primary is not None:
            snap["product_image_id"] = str(primary.id)
            snap["product_image_url"] = f"{IMAGE_URL_PREFIX}{primary.id}?v={primary.sha256[:12]}"
    return snap


def primary_image_url_for_product(db: Session, product_id: uuid.UUID) -> str | None:
    """Return the primary photo URL for a product, or None if no photo exists.

    Used to resolve images for historical requests whose snapshot pre-dates
    image capture.
    """
    img = (
        db.query(MerchandiseProductImage)
        .filter(
            MerchandiseProductImage.product_id == product_id,
            MerchandiseProductImage.kind == IMAGE_KIND_PHOTO,
        )
        .order_by(MerchandiseProductImage.display_order, MerchandiseProductImage.created_at)
        .first()
    )
    if img is None:
        return None
    return f"{IMAGE_URL_PREFIX}{img.id}?v={img.sha256[:12]}"
