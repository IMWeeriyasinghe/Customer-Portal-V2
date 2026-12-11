import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.merchandise_catalogue import ArtworkOut, CatalogueProductOut

TSHIRT_SIZES = ("XS", "S", "M", "L", "XL", "2XL", "3XL", "Mixed")


class MerchandiseDetailsIn(BaseModel):
    """Optional category-specific details (v2.19.0). Every field is optional;
    which fields a category accepts is enforced in the endpoint
    (merchandise_catalogue.CATEGORY_DETAIL_FIELDS) so an unrelated payload
    can never ride along. Plain text only - no file references or markup."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    size: Literal[TSHIRT_SIZES] | None = None  # type: ignore[valid-type]
    colour: str | None = Field(default=None, max_length=60)
    design: str | None = Field(default=None, max_length=500)
    value: Decimal | None = Field(default=None, gt=0, le=100000, max_digits=8, decimal_places=2)
    message: str | None = Field(default=None, max_length=500)
    delivery_date: date | None = None


class MerchandiseItemOut(BaseModel):
    key: str
    label: str
    description: str
    # Optional category-specific detail fields this item accepts (v2.19.0).
    detail_fields: list[str] = []


class MerchandiseClientOut(BaseModel):
    id: uuid.UUID
    name: str


class MerchandiseCatalogueOut(BaseModel):
    items: list[MerchandiseItemOut]
    eligible_clients: list[MerchandiseClientOut]
    # "null" (ticket creation disabled - requests are only recorded) or
    # "hubspot". Lets the UI word the outcome honestly before submitting.
    ticket_mode: str
    # True during View-As: the form is shown for inspection only and the
    # submit endpoint refuses the request (v2.17.2).
    read_only: bool = False
    # v2.29.0: True for a Portal Super Administrator - the form must ask
    # which client the request is for and never pre-select one.
    client_selection_required: bool = False
    # v2.20.0: published Branded Merchandise products (customer projection).
    products: list[CatalogueProductOut] = []
    # Optional customer branding artwork upload limits (Branded Merchandise).
    artwork_max_bytes: int = 0
    artwork_types: list[str] = []


class MerchandiseRequestIn(BaseModel):
    client_id: uuid.UUID
    item_key: str = Field(min_length=1, max_length=64)
    # Additional details / special requirements (free text).
    comment: str | None = Field(default=None, max_length=2000)
    quantity: int = Field(default=1, ge=1, le=1000)
    # Required (and only accepted) for item_key "other".
    custom_item_name: str | None = Field(default=None, max_length=120)
    details: MerchandiseDetailsIn | None = None
    # Branded Merchandise (v2.20.0): required for that category, refused for
    # every other. Re-validated at submission (published, available, variant
    # belongs to the product).
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    # Optional artwork previously uploaded by the same user for the same client.
    artwork_id: uuid.UUID | None = None
    idempotency_key: uuid.UUID


class MerchandiseRequestOut(BaseModel):
    """What the requester sees - never a HubSpot error body or token."""

    id: uuid.UUID
    reference: str
    status: str
    client_id: uuid.UUID
    item_key: str
    item_label: str
    quantity: int = 1
    custom_item_name: str | None = None
    details: dict[str, str] = {}
    product_snapshot: dict | None = None
    artwork: ArtworkOut | None = None
    submitted_at: datetime | None = None
    created_at: datetime
    hubspot_ticket_id: str | None = None
    message: str


class MerchandiseMyRequestOut(BaseModel):
    """Customer-facing view of their own past request (v2.25.0)."""

    id: uuid.UUID
    reference: str
    status: str
    client_id: uuid.UUID
    client_name: str = ""
    item_key: str
    item_label: str
    item_display_name: str = ""
    quantity: int = 1
    custom_item_name: str | None = None
    details: dict[str, str] = {}
    product_snapshot: dict | None = None
    product_name: str | None = None
    variant_description: str | None = None
    product_thumbnail_url: str | None = None
    has_artwork: bool = False
    artwork: ArtworkOut | None = None
    comment: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime
    hubspot_ticket_id: str | None = None
    fulfilment_stage: str | None = None
    fulfilment_stage_name: str | None = None
    fulfilment_synced_label: str | None = None
    fulfilment_last_stage_changed_at: datetime | None = None
    message: str


class MerchandiseMyRequestsPage(BaseModel):
    items: list[MerchandiseMyRequestOut]
    next_cursor: str | None = None
    total_count: int = 0


class AdminMerchandiseRequestOut(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    client_id: uuid.UUID
    client_name: str
    item_key: str
    item_label: str
    requester_name: str
    requester_email: str
    comment: str | None = None
    quantity: int = 1
    custom_item_name: str | None = None
    details: dict[str, str] = {}
    product_id: uuid.UUID | None = None
    variant_id: uuid.UUID | None = None
    # Frozen at submission - shown even if the product was later renamed,
    # unpublished or archived.
    product_snapshot: dict | None = None
    artwork: ArtworkOut | None = None
    hubspot_ticket_id: str | None = None
    attempt_count: int
    last_error_code: str | None = None
    last_error: str | None = None
    environment: str
    created_at: datetime
    submitted_at: datetime | None = None
    last_attempt_at: datetime | None = None
    reconciled_at: datetime | None = None


class AdminMerchandiseRequestPage(BaseModel):
    items: list[AdminMerchandiseRequestOut]
    total: int
    page: int
    page_size: int


class HubSpotCheckItemOut(BaseModel):
    check: str
    status: Literal["PASS", "WARN", "FAIL", "NOT_CONFIGURED"]
    detail: str


class HubSpotCheckOut(BaseModel):
    """v2.21.0 read-only HubSpot configuration check (never includes the credential)."""

    environment: str
    transport: str
    test_tickets: bool
    link_records: bool
    # Number of named requesters allowed to create live tickets outside prod
    # (0 = no restriction). Emails are not returned.
    live_requesters: int
    # True only when every required check passes (see hubspot_ready).
    ready: bool
    checked_at: datetime
    checks: list[HubSpotCheckItemOut]


class AdminResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=300)


class AdminLinkTicketIn(AdminResolveIn):
    hubspot_ticket_id: str = Field(min_length=1, max_length=64, pattern=r"^[0-9]+$")


# --- v2.25.0 enriched admin schemas ---

class StageTransitionOut(BaseModel):
    id: uuid.UUID
    from_stage: str | None = None
    to_stage: str
    to_stage_name: str | None = None
    observed_at: datetime
    hubspot_updated_at: datetime | None = None


class NotificationEventSummaryOut(BaseModel):
    id: uuid.UUID
    event_type: str
    status: str
    sent_at: datetime | None = None
    attempts: int
    recipient_count: int | None = None


class AdminMerchandiseRequestDetailOut(AdminMerchandiseRequestOut):
    """Extended detail view with fulfilment timeline."""
    fulfilment_stage: str | None = None
    fulfilment_stage_name: str | None = None
    fulfilment_last_sync_at: datetime | None = None
    thumbnail_url: str | None = None
    hubspot_ticket_url: str | None = None
    stage_transitions: list[StageTransitionOut] = []
    notification_events: list[NotificationEventSummaryOut] = []


class AdminMerchandiseRequestListItem(AdminMerchandiseRequestOut):
    """List view with fulfilment stage and thumbnail."""
    fulfilment_stage: str | None = None
    fulfilment_stage_name: str | None = None
    fulfilment_last_sync_at: datetime | None = None
    thumbnail_url: str | None = None
    hubspot_ticket_url: str | None = None


class AdminMerchandiseRequestListPage(BaseModel):
    items: list[AdminMerchandiseRequestListItem]
    total: int
    page: int
    page_size: int


# --- v2.25.0 runtime config schemas ---

class HubSpotOwnerOut(BaseModel):
    id: str
    email: str
    first_name: str
    last_name: str
    is_active: bool


class HubSpotOwnersOut(BaseModel):
    owners: list[HubSpotOwnerOut]
    current_owner_id: str | None = None
    current_owner_name: str | None = None
    source: str = "none"


class HubSpotOwnerConfigOut(BaseModel):
    owner_id: str | None = None
    owner_name: str | None = None
    source: str


class SetHubSpotOwnerIn(BaseModel):
    owner_id: str | None = None


class SetNotificationConfigIn(BaseModel):
    recipients: list[str]


class NotificationConfigOut(BaseModel):
    recipients: list[str]
    initialized: bool


class DirectoryPersonOut(BaseModel):
    object_id: str
    display_name: str
    email: str | None = None
    upn: str | None = None
    job_title: str | None = None
    department: str | None = None
    has_photo: bool = False


class DirectorySearchOut(BaseModel):
    results: list[DirectoryPersonOut]
    query: str


class DirectoryOwnerMatchOut(DirectoryPersonOut):
    hubspot_owner_id: str | None = None
    hubspot_owner_active: bool = False
    hubspot_match_status: str = "no_match"


class DirectoryGroupOut(BaseModel):
    """A mail-enabled Entra group usable as a notification recipient."""
    object_id: str
    display_name: str
    email: str | None = None
    group_types: list[str] = []
    is_unified: bool = False  # M365 group (groupTypes contains "Unified")


class DirectoryRecipientOut(BaseModel):
    """A person or mail-enabled group discovered through Entra directory search."""
    object_id: str
    display_name: str
    email: str | None = None
    upn: str | None = None
    recipient_type: str  # "person" | "group"
    job_title: str | None = None
    department: str | None = None
    has_photo: bool = False
    # Group-only fields
    is_unified: bool = False


class DirectoryRecipientSearchOut(BaseModel):
    results: list[DirectoryRecipientOut]
    query: str
    group_search_available: bool = True
