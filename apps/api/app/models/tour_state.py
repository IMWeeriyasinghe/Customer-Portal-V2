"""
Per-user product tour progress (Phase 1 guided tours). One row per
(user_id, tour_id) - a replay or a status transition updates the row in
place, it never duplicates. ``never_shown`` is a read-path-only status,
synthesized whenever no row exists yet for a given tour_id - it is never
persisted, so a brand-new tour definition shipped in a later release is
automatically "never shown" for every existing user without a migration.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, Integer, PrimaryKeyConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

STATUS_OFFERED = "offered"
STATUS_STARTED = "started"
STATUS_COMPLETED = "completed"
STATUS_SKIPPED = "skipped"
STATUS_MAYBE_LATER = "maybe_later"

# "never_shown" is deliberately excluded - it is synthesized by the read
# path for a missing row and must never be written to this column.
TOUR_STATUSES = (STATUS_OFFERED, STATUS_STARTED, STATUS_COMPLETED, STATUS_SKIPPED, STATUS_MAYBE_LATER)

# Terminal: a replay write must never regress one of these back to
# "started" - only refresh updated_at (see services/tour_state.py).
TERMINAL_STATUSES = (STATUS_COMPLETED, STATUS_SKIPPED)


class UserTourState(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "user_tour_states"
    __table_args__ = (
        ForeignKeyConstraint(["user_id"], ["users.id"]),
        UniqueConstraint("user_id", "tour_id", name="uq_user_tour_states_user_id_tour_id"),
        PrimaryKeyConstraint("id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column()
    tour_id: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default=STATUS_OFFERED, nullable=False)
    last_step_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
