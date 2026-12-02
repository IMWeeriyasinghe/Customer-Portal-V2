import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

AUDIENCE_CLIENT_SPECIFIC = "client_specific"
AUDIENCE_ALL_CLIENTS = "all_clients"
RESOURCE_TYPE_UPLOADED_FILE = "uploaded_file"
RESOURCE_TYPE_EXTERNAL_LINK = "external_link"


class ClientDocument(UUIDPKMixin, TimestampMixin, Base):
    """
    One client brochure / informational document, either an uploaded PDF or an
    external HTTPS link (resource_type), and scoped to one client or visible to
    all eligible users (audience). Added in v2.16.0; audience + resource_type
    added in v2.26.0.

    Uploaded files live in the dedicated private client-documents store
    (app/services/content_storage.py::get_document_storage) under the
    server-generated `storage_object_name`. External links store a validated
    HTTPS URL in `external_url`; storage columns are null for those rows.

    client_id is null for all_clients resources (not tied to one client).

    Deletion is a soft delete (`deleted_at`): the row is kept for the audit
    trail and is excluded from every listing and content read, and the blob
    is removed after the delete commits (uploaded_file only).
    """

    __tablename__ = "client_documents"
    __table_args__ = (
        Index("ix_client_documents_client_id_deleted_at", "client_id", "deleted_at"),
        Index("ix_client_documents_audience_deleted_at", "audience", "deleted_at"),
        UniqueConstraint("storage_object_name", name="uq_client_documents_storage_object_name"),
    )

    # Nullable for all_clients resources (no single owning client)
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clients.id"), nullable=True)
    title: Mapped[str] = mapped_column(Unicode(200))
    description: Mapped[str | None] = mapped_column(Unicode(1000), nullable=True)

    # --- Audience & resource type (v2.26.0) ---
    audience: Mapped[str] = mapped_column(String(32), default=AUDIENCE_CLIENT_SPECIFIC)
    resource_type: Mapped[str] = mapped_column(String(32), default=RESOURCE_TYPE_UPLOADED_FILE)
    # HTTPS URL for external_link resources; null for uploaded_file
    external_url: Mapped[str | None] = mapped_column(Unicode(2048), nullable=True)

    # --- Uploaded-file fields (null for external_link resources) ---
    # Display label only (uploader's original filename), used for the
    # download filename. Never used as a storage path.
    original_filename: Mapped[str | None] = mapped_column(Unicode(255), nullable=True)
    storage_object_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)

    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    file_replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
