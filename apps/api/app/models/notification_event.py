"""
Merchandise notification outbox (v2.25.0).

Reliable at-least-once delivery for internal and customer notification emails.
Multi-instance concurrency is handled via the atomic claimed_until lease +
worker_id fencing token; APScheduler max_instances=1 alone is NOT sufficient
across multiple Azure App Service instances.

Status values: pending | processing | retry | sent | simulated | skipped |
               failed | uncertain
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class MerchandiseNotificationEvent(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "merchandise_notification_events"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_mne_idempotency_key"),
        Index("ix_mne_claimable", "status", "claimed_until"),
        Index("ix_mne_source_id", "source_id"),
    )

    # "internal_new_request" | "customer_stage_transition"
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # merchandise_requests.id
    source_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    # merchandise_stage_transitions.id (for customer_stage_transition events)
    transition_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    # Format: internal_new_request:{request_id} | customer_stage_transition:{transition_id}
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    # Atomic lease: claimed until this timestamp (another worker may reclaim after expiry).
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Fencing token set alongside claimed_until to detect stale claims.
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # JSON list of recipient addresses captured at event creation time.
    # NULL means "resolve from runtime config at send time" (internal_new_request).
    recipient_snapshot: Mapped[str | None] = mapped_column(Unicode(4000), nullable=True)
    # JSON list of addresses actually delivered to, written after send.
    delivered_to: Mapped[str | None] = mapped_column(Unicode(4000), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set for retry; processor skips events whose retry_after > NOW().
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Unicode(512), nullable=True)
