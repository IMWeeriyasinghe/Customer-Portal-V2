"""
Legal / investigation hold on audit rows (Phase 7 completion).

While an ACTIVE hold (``released_at IS NULL``) matches a row, that row is
exempt from the retention archive+purge job - it is never moved to cold
storage and never physically deleted, regardless of its age.

A hold is coarse and declarative: it names a scope, not a row set, so it
keeps matching rows that arrive after the hold is placed.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin, utcnow

# scope_kind values
HOLD_SCOPE_ALL = "all"          # every audit row
HOLD_SCOPE_ACTION = "action"    # rows whose action == scope_value
HOLD_SCOPE_ACTOR = "actor"      # rows whose actor_user_id == scope_value (uuid str)
HOLD_SCOPE_TARGET = "target"    # rows whose target_id == scope_value
HOLD_SCOPE_KINDS = (HOLD_SCOPE_ALL, HOLD_SCOPE_ACTION, HOLD_SCOPE_ACTOR, HOLD_SCOPE_TARGET)


class AuditHold(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "audit_holds"

    scope_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # Empty for scope_kind == "all"; otherwise the action key / actor uuid /
    # target id the hold matches on.
    scope_value: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    reason: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    placed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    released_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
