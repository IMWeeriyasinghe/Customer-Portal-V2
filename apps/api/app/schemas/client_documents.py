import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ClientDocumentOut(BaseModel):
    """Client-facing projection - no storage name, hash or uploader identity."""

    id: uuid.UUID
    title: str
    description: str | None = None
    uploaded_at: datetime
    updated_at: datetime
    size_bytes: int


class ClientDocumentGroupOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    documents: list[ClientDocumentOut]


class AdminClientDocumentOut(BaseModel):
    """Management projection (client_documents.manage only)."""

    id: uuid.UUID
    client_id: uuid.UUID
    client_name: str
    title: str
    description: str | None = None
    original_filename: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime
    updated_at: datetime
    uploaded_by_label: str | None = None
    updated_by_label: str | None = None
    file_replaced_at: datetime | None = None


class AdminClientDocumentPage(BaseModel):
    items: list[AdminClientDocumentOut]
    total: int
    page: int
    page_size: int


class ClientDocumentMetadataUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)


class DocumentClientOption(BaseModel):
    id: uuid.UUID
    name: str
