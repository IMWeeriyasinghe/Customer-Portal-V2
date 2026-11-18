import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class MerchandiseItemOut(BaseModel):
    key: str
    label: str
    description: str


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


class MerchandiseRequestIn(BaseModel):
    client_id: uuid.UUID
    item_key: str = Field(min_length=1, max_length=64)
    # Additional details / special requirements (free text).
    comment: str | None = Field(default=None, max_length=2000)
    quantity: int = Field(default=1, ge=1, le=1000)
    # Required (and only accepted) for item_key "other".
    custom_item_name: str | None = Field(default=None, max_length=120)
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
    submitted_at: datetime | None = None
    created_at: datetime
    hubspot_ticket_id: str | None = None
    message: str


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


class AdminResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=300)


class AdminLinkTicketIn(AdminResolveIn):
    hubspot_ticket_id: str = Field(min_length=1, max_length=64, pattern=r"^[0-9]+$")
