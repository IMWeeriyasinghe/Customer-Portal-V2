"""Branded Merchandise catalogue schemas (v2.20.0)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Every measurement is centimetres; a value outside this range is a typo.
MEASUREMENT_MIN_CM = 0.1
MEASUREMENT_MAX_CM = 1000

_Option = Field(min_length=1, max_length=40)


class ColourIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=60)
    # Optional visual swatch; the name is always shown as text too.
    hex: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")


class ProductFieldsIn(BaseModel):
    """Editable product fields. On PATCH only the supplied fields change."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=120)
    product_type: str | None = Field(default=None, min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=2000)
    sku: str | None = Field(default=None, max_length=64)
    is_available: bool | None = None
    display_order: int | None = Field(default=None, ge=0, le=100000)
    sizes: list[str] | None = Field(default=None, max_length=30)
    colours: list[ColourIn] | None = Field(default=None, max_length=30)
    measurement_fields: list[str] | None = Field(default=None, max_length=12)
    # {size or "" (unsized product): {field label: centimetres}}
    measurements: dict[str, dict[str, float]] | None = None
    size_note: str | None = Field(default=None, max_length=300)


class ProductCreateIn(ProductFieldsIn):
    name: str = Field(min_length=2, max_length=120)
    product_type: str = Field(min_length=2, max_length=60)


class VariantIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: uuid.UUID | None = None
    size: str = Field(default="", max_length=40)
    colour: str = Field(default="", max_length=60)
    is_available: bool = True
    sku: str | None = Field(default=None, max_length=64)
    measurements: dict[str, float] | None = None


class VariantsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variants: list[VariantIn] = Field(max_length=200)


class StatusChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["publish", "unpublish", "archive", "restore"]


class ImageUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    alt_text: str | None = Field(default=None, max_length=200)


class ImageOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Photo ids in display order; the first becomes the primary image.
    image_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)


class ColourOut(BaseModel):
    name: str
    hex: str | None = None


class ProductImageOut(BaseModel):
    id: uuid.UUID
    kind: Literal["photo", "size_guide"]
    # Authorization-checked, cache-busted app URL - never a blob/SAS URL.
    url: str
    alt_text: str | None = None
    width: int
    height: int
    size_bytes: int
    display_order: int


class VariantOut(BaseModel):
    id: uuid.UUID
    size: str
    colour: str
    is_available: bool
    sku: str | None = None
    measurements: dict[str, float] | None = None
    # True when submitted requests reference it (it can then only be marked
    # unavailable, never removed). Management projection only.
    in_use: bool = False


class CatalogueProductOut(BaseModel):
    """What a customer (or a Management preview) sees. No SKUs."""

    id: uuid.UUID
    name: str
    product_type: str
    description: str | None = None
    status: str
    is_available: bool
    sizes: list[str]
    colours: list[ColourOut]
    measurement_fields: list[str]
    measurements: dict[str, dict[str, float]]
    size_note: str | None = None
    images: list[ProductImageOut]
    size_guide: ProductImageOut | None = None
    variants: list[VariantOut]


class AdminProductOut(CatalogueProductOut):
    sku: str | None = None
    display_order: int
    created_at: datetime
    updated_at: datetime
    published_at: datetime | None = None
    archived_at: datetime | None = None
    request_count: int = 0
    # Why the product cannot be published yet ([] when it can).
    publish_blockers: list[str] = []


class AdminProductSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    product_type: str
    status: str
    is_available: bool
    primary_image: ProductImageOut | None = None
    variant_count: int
    available_variant_count: int
    display_order: int
    updated_at: datetime


class AdminProductPage(BaseModel):
    items: list[AdminProductSummaryOut]
    total: int
    page: int
    page_size: int


class ArtworkOut(BaseModel):
    id: uuid.UUID
    original_filename: str
    content_type: str
    size_bytes: int
