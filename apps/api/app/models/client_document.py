import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class ClientDocument(UUIDPKMixin, TimestampMixin, Base):
    """
    One client-specific PDF (brochure / informational document) uploaded by
    Dijital Team for a single client (Client Services, v2.16.0).

    The file itself lives in the dedicated private client-documents store
    (app/services/content_storage.py::get_document_storage) under the
    server-generated `storage_object_name` - never in SQL, never under a
    client-supplied name, and never in the announcement media store that
    GET /api/v1/dashboard/media/{filename} serves.

    Deletion is a soft delete (`deleted_at`): the row is kept for the audit
    trail and is excluded from every listing and content read, and the blob
    is removed after the delete commits.
    """

    __tablename__ = "client_documents"
    __table_args__ = (
        Index("ix_client_documents_client_id_deleted_at", "client_id", "deleted_at"),
        UniqueConstraint("storage_object_name", name="uq_client_documents_storage_object_name"),
    )

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"))
    title: Mapped[str] = mapped_column(Unicode(200))
    description: Mapped[str | None] = mapped_column(Unicode(1000), nullable=True)
    # Display label only (the uploader's original filename), used for the
    # download filename. Never used as a storage path.
    original_filename: Mapped[str] = mapped_column(Unicode(255))
    storage_object_name: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(64), default="application/pdf")
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    file_replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
