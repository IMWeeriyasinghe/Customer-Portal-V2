import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# Result classification - mirrors the invitation delivery_status vocabulary
# (never "delivered": Graph HTTP 202 is submission, not proof of inbox
# receipt) plus "blocked" for a request the policy refused before Graph.
RESULT_SUBMITTED = "submitted"
RESULT_FAILED = "failed"
RESULT_BLOCKED = "blocked"

DELIVERY_TEST_RESULTS: tuple[str, ...] = (RESULT_SUBMITTED, RESULT_FAILED, RESULT_BLOCKED)


class MailDeliveryTest(UUIDPKMixin, TimestampMixin, Base):
    """
    One administrator-initiated mail-delivery diagnostic (2.3.1). Entirely
    separate from PortalInvitation - sending one never creates an Entra
    guest, a portal invitation, or any form of portal access; it only
    proves whether the configured mail transport can reach an address.

    `created_at` (from TimestampMixin) is the request timestamp, used for
    the per-administrator cooldown and the rolling hourly/daily caps.
    """

    __tablename__ = "mail_delivery_tests"
    __table_args__ = (
        Index("ix_mail_delivery_tests_requested_by_created_at", "requested_by_user_id", "created_at"),
    )

    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    recipient_normalized: Mapped[str] = mapped_column(String(320))
    recipient_scope: Mapped[str] = mapped_column(String(16))  # "internal" | "external" | "unknown"
    environment: Mapped[str] = mapped_column(String(32))
    policy: Mapped[str] = mapped_column(String(32))
    transport: Mapped[str] = mapped_column(String(16))
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    result: Mapped[str] = mapped_column(String(16))
    failure_reason: Mapped[str] = mapped_column(Unicode(500), default="", nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
