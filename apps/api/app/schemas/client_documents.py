import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ClientDocumentOut(BaseModel):
    """Client-facing projection - no storage name, hash or uploader identity."""

    id: uuid.UUID
    title: str
    description: str | None = None
    audience: str
    resource_type: str
    # Only present for external_link resources
    external_url: str | None = None
    # Only present for uploaded_file resources
    uploaded_at: datetime
    updated_at: datetime
    size_bytes: int | None = None


class ClientDocumentGroupOut(BaseModel):
    client_id: uuid.UUID | None
    client_name: str
    documents: list[ClientDocumentOut]


class AdminClientDocumentOut(BaseModel):
    """Management projection (client_documents.manage only)."""

    id: uuid.UUID
    client_id: uuid.UUID | None = None
    client_name: str | None = None
    title: str
    description: str | None = None
    audience: str
    resource_type: str
    external_url: str | None = None
    # Uploaded-file fields (null for external_link)
    original_filename: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    file_replaced_at: datetime | None = None
    uploaded_at: datetime
    updated_at: datetime
    uploaded_by_label: str | None = None
    updated_by_label: str | None = None


class AdminClientDocumentPage(BaseModel):
    items: list[AdminClientDocumentOut]
    total: int
    page: int
    page_size: int


class ClientDocumentMetadataUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    audience: Literal["client_specific", "all_clients"] | None = None
    # client_id may be changed when switching between audiences
    client_id: uuid.UUID | None = None
    # external_url may be updated for external_link resources
    external_url: str | None = Field(default=None, max_length=2048)


class DocumentClientOption(BaseModel):
    id: uuid.UUID
    name: str


class ClientDocumentFiltersOut(BaseModel):
    """(v2.30.0) Client options for the customer-side Brochures & Documents
    filter. ``global_view`` is True only for a Portal Super Administrator
    (effective identity), whose list spans every active external client."""

    global_view: bool = False
    clients: list[DocumentClientOption] = []
