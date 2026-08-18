import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class ViewAsSession(UUIDPKMixin, TimestampMixin, Base):
    """
    Server-side admin view-as lifecycle (FLOW.md §5). The authenticated
    actor is always actor_user_id; target_user_id is the effective scope
    granted for the session's duration. Never grants write beyond admin
    policy, and is always visible in the UI while active.
    """

    __tablename__ = "view_as_sessions"

    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    target_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str] = mapped_column(String(512))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
