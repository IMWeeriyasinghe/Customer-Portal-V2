import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# Request lifecycle (app/services/merchandise.py owns every transition):
#   PENDING        - claimed, HubSpot call in flight (or about to be)
#   SUBMITTED      - HubSpot confirmed the ticket (hubspot_ticket_id set)
#   RECORDED_ONLY  - stored; ticket creation disabled (HUBSPOT_TRANSPORT=null)
#   FAILED         - HubSpot definitely did NOT create a ticket; retry allowed
#   UNCERTAIN      - the call may or may not have created a ticket (timeout,
#                    5xx, dropped connection, stale PENDING). Never retried
#                    automatically; reconciled by searching for the portal
#                    reference, or resolved by an administrator.
STATUS_PENDING = "PENDING"
STATUS_SUBMITTED = "SUBMITTED"
STATUS_RECORDED_ONLY = "RECORDED_ONLY"
STATUS_FAILED = "FAILED"
STATUS_UNCERTAIN = "UNCERTAIN"
MERCHANDISE_STATUSES = (STATUS_PENDING, STATUS_SUBMITTED, STATUS_RECORDED_ONLY, STATUS_FAILED, STATUS_UNCERTAIN)


class MerchandiseRequest(UUIDPKMixin, TimestampMixin, Base):
    """
    One standard-merchandise request (one item per request, v2.17.0).
    `idempotency_key` is generated once per form instance by the browser and
    is UNIQUE, so a double-click, a retry, or two concurrent submits of the
    same form can never create two rows - or two HubSpot tickets.
    """

    __tablename__ = "merchandise_requests"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_merchandise_requests_idempotency_key"),
        Index("ix_merchandise_requests_requester_created", "requester_user_id", "created_at"),
        Index("ix_merchandise_requests_status", "status"),
    )

    idempotency_key: Mapped[uuid.UUID] = mapped_column()
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"))
    requester_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    requester_name: Mapped[str] = mapped_column(Unicode(256))
    requester_email: Mapped[str] = mapped_column(String(320))
    item_key: Mapped[str] = mapped_column(String(64))
    # Free-text "additional details / special requirements" (size, colour,
    # voucher value, delivery date, ... until structured fields exist).
    comment: Mapped[str | None] = mapped_column(Unicode(2000), nullable=True)
    # v2.17.2: positive whole number; 1 for rows recorded before it existed.
    quantity: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    # v2.17.2: required for item_key == "other" only.
    custom_item_name: Mapped[str | None] = mapped_column(Unicode(120), nullable=True)
    # v2.19.0: validated category-specific details {field: plain-text value};
    # NULL for rows recorded before it existed.
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # v2.20.0 Branded Merchandise: the catalogue product/variant requested,
    # plus an immutable snapshot (name, type, SKU, size, colour, measurements)
    # taken at submission, so later catalogue edits never change what was
    # asked for. NULL for every other category and for older rows (a historic
    # "t_shirt" request keeps its own item_key and details).
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("merchandise_products.id"), nullable=True, index=True
    )
    variant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("merchandise_variants.id"), nullable=True, index=True
    )
    product_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_PENDING)
    hubspot_ticket_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Sanitised, operator-facing; never a token, header or response body.
    last_error: Mapped[str | None] = mapped_column(Unicode(500), nullable=True)
    environment: Mapped[str] = mapped_column(String(32))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v2.25.0 HubSpot fulfilment tracking columns (nullable; NULL = not yet synced).
    fulfilment_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fulfilment_stage_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # Last time the stage actually changed (not just re-verified).
    fulfilment_last_stage_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Last time the ticket was successfully read from HubSpot (even if stage unchanged).
    fulfilment_last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set at submission time; prevents retrospective internal notifications
    # for historical requests reconciled by the sync service.
    notification_eligible_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def reference(self) -> str:
        """Short, human-quotable portal reference, e.g. MR-1A2B3C4D."""
        return f"MR-{self.id.hex[:8].upper()}"
