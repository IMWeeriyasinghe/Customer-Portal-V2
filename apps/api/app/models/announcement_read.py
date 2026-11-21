"""
Per-user What's New acknowledgement (2.22.0). One row per
(user_id, announcement_id); a repeat acknowledgement is a no-op, never a
duplicate. Deliberately separate from user_tour_states: acknowledging an
announcement never completes a tour, and completing a tour never
acknowledges an announcement.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, PrimaryKeyConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class UserAnnouncementRead(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "user_announcement_reads"
    __table_args__ = (
        ForeignKeyConstraint(["user_id"], ["users.id"]),
        UniqueConstraint("user_id", "announcement_id", name="uq_user_announcement_reads_user_announcement"),
        PrimaryKeyConstraint("id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    announcement_id: Mapped[str] = mapped_column(String(128))
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
