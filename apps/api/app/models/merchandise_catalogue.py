import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# Publication lifecycle (v2.20.0). Only PUBLISHED products are visible to
# customers; nothing is ever hard-deleted once created (ARCHIVED keeps the
# row, its variants and images for historical requests and reporting).
PRODUCT_DRAFT = "DRAFT"
PRODUCT_PUBLISHED = "PUBLISHED"
PRODUCT_UNPUBLISHED = "UNPUBLISHED"
PRODUCT_ARCHIVED = "ARCHIVED"
PRODUCT_STATUSES = (PRODUCT_DRAFT, PRODUCT_PUBLISHED, PRODUCT_UNPUBLISHED, PRODUCT_ARCHIVED)

IMAGE_KIND_PHOTO = "photo"
IMAGE_KIND_SIZE_GUIDE = "size_guide"


class MerchandiseProduct(UUIDPKMixin, TimestampMixin, Base):
    """
    One Management-maintained Branded Merchandise product (v2.20.0) - a
    deliberately small catalogue, not an e-commerce engine: no prices, stock,
    carts or fulfilment.

    Options are configured per product: `sizes` and `colours` are the ordered
    lists the product offers (either may be empty - a pen may only have
    colours, an umbrella neither), and the requestable combinations are the
    explicit `MerchandiseVariant` rows. Measurements are product-specific
    and always centimetres: `measurement_fields` names the dimensions this
    product uses and `measurements` holds the values Management entered,
    one row per size (or a single row keyed "" for an unsized product).
    Nothing is ever invented for a value Management did not enter.
    """

    __tablename__ = "merchandise_products"
    __table_args__ = (Index("ix_merchandise_products_status_order", "status", "display_order"),)

    name: Mapped[str] = mapped_column(Unicode(120))
    product_type: Mapped[str] = mapped_column(Unicode(60))
    description: Mapped[str | None] = mapped_column(Unicode(2000), nullable=True)
    sku: Mapped[str | None] = mapped_column(Unicode(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=PRODUCT_DRAFT)
    # Product-level availability: a published product can be shown as
    # "currently unavailable" (not requestable) without unpublishing it.
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    # [str] - ordered option values; [] when the product has no such option.
    sizes: Mapped[list] = mapped_column(JSON, default=list)
    # [{"name": str, "hex": "#RRGGBB" | null}] - hex is an optional swatch.
    colours: Mapped[list] = mapped_column(JSON, default=list)
    # [str] - dimension labels (cm), e.g. "Chest width (flat)", "Open diameter".
    measurement_fields: Mapped[list] = mapped_column(JSON, default=list)
    # {size_or_"": {field_label: number}} - only values Management entered.
    measurements: Mapped[dict] = mapped_column(JSON, default=dict)
    # Free-text sizing/fit note, e.g. "Adjustable strap" for a cap.
    size_note: Mapped[str | None] = mapped_column(Unicode(300), nullable=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MerchandiseVariant(UUIDPKMixin, TimestampMixin, Base):
    """
    One requestable size/colour combination of a product. `size`/`colour`
    are "" (never NULL) when the product has no such option, so the UNIQUE
    constraint rejects duplicate combinations identically on SQLite and Azure
    SQL (which disagree on NULL uniqueness). A variant referenced by a
    request is never deleted - it is marked unavailable instead.
    """

    __tablename__ = "merchandise_variants"
    __table_args__ = (
        UniqueConstraint("product_id", "size", "colour", name="uq_merchandise_variants_product_size_colour"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merchandise_products.id"), index=True)
    size: Mapped[str] = mapped_column(Unicode(40), default="")
    colour: Mapped[str] = mapped_column(Unicode(60), default="")
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
    sku: Mapped[str | None] = mapped_column(Unicode(64), nullable=True)
    # Optional variant-specific measurements {field_label: number} (cm) that
    # override the product's size row for this combination.
    measurements: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)


class MerchandiseProductImage(UUIDPKMixin, TimestampMixin, Base):
    """
    A product photograph or size-guide image. The bytes live in the private
    merchandise image store under the server-generated `storage_object_name`
    and are only streamed by the authorization-checked image endpoint. The
    primary photo is the photo with the lowest `display_order`. Replacing an
    image creates a NEW row/object (so cached URLs never show stale bytes)
    and removes the old object only after the commit.
    """

    __tablename__ = "merchandise_product_images"
    __table_args__ = (
        UniqueConstraint("storage_object_name", name="uq_merchandise_product_images_object"),
        Index("ix_merchandise_product_images_product_kind", "product_id", "kind", "display_order"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merchandise_products.id"))
    kind: Mapped[str] = mapped_column(String(16), default=IMAGE_KIND_PHOTO)
    storage_object_name: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    alt_text: Mapped[str | None] = mapped_column(Unicode(200), nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class MerchandiseRequestArtwork(UUIDPKMixin, TimestampMixin, Base):
    """
    Optional customer-supplied branding artwork for a Branded Merchandise
    request. Uploaded first (bound to the uploader and one of their eligible
    clients), then attached when the request is submitted. Lives in its own
    private store - never readable through any catalogue endpoint. Unattached
    uploads older than MERCHANDISE_ARTWORK_ORPHAN_HOURS are swept.
    """

    __tablename__ = "merchandise_request_artworks"
    __table_args__ = (
        UniqueConstraint("storage_object_name", name="uq_merchandise_request_artworks_object"),
        Index("ix_merchandise_request_artworks_request", "request_id"),
    )

    request_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("merchandise_requests.id"), nullable=True)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"))
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    original_filename: Mapped[str] = mapped_column(Unicode(255))
    storage_object_name: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
