import uuid

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class AuditEvent(UUIDPKMixin, TimestampMixin, Base):
    """Append-only security/administration action log (FLOW.md §6/§14). Never mutated or deleted."""

    __tablename__ = "audit_events"

    # Composite indexes for the audit list, which always orders by
    # created_at DESC (with id as the deterministic tiebreaker / keyset
    # cursor key). Portable ascending b-tree - SQLite and Azure SQL both
    # scan it backwards for the DESC order and use it for the keyset
    # predicate `created_at < ? OR (created_at = ? AND id < ?)`.
    # Migration a1b2c3d4e5f6.
    __table_args__ = (
        Index("ix_audit_events_created_at_id", "created_at", "id"),
        Index("ix_audit_events_actor_user_id_created_at", "actor_user_id", "created_at"),
        Index("ix_audit_events_action_created_at", "action", "created_at"),
    )

    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(128), index=True)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str] = mapped_column(String(64), default="")
    target_id: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    # The application session (user_sessions.id) the action happened in, when
    # known - lets the audit UI correlate an action to its sign-in. Nullable
    # String(64), migration f8c9d0e1f2a3. Deliberately NOT a hard FK: a
    # session row may be pruned by retention long before its audit rows.
    app_session_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
