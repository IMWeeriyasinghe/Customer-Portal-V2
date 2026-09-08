from datetime import datetime

from sqlalchemy import JSON, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

SOURCE_MANUAL = "manual"
SOURCE_SCHEDULED = "scheduled"


class SyncRun(UUIDPKMixin, TimestampMixin, Base):
    """
    One integration execution. step_results carries per-stage detail
    (counts, status, sanitized failure) as structured JSON — folded from a
    separate sync_steps table for the initial release (FLOW.md §6 revision
    note); split out later only if independent per-stage retry/query is
    required.
    """

    __tablename__ = "sync_runs"

    # The run list / audit timeline order by started_at DESC with id as the
    # keyset tiebreaker. Migration a1b2c3d4e5f6.
    __table_args__ = (Index("ix_sync_runs_started_at_id", "started_at", "id"),)

    correlation_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")  # RUNNING | SUCCESS | FAILED
    mode: Mapped[str] = mapped_column(String(16), default="DRY_RUN")  # DRY_RUN | LIVE
    source: Mapped[str] = mapped_column(String(16), default=SOURCE_MANUAL)  # manual | scheduled
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    step_results: Mapped[dict] = mapped_column(JSON, default=dict)
    sanitized_error: Mapped[str] = mapped_column(String(2000), default="")


class SyncLock(Base):
    """
    Single-row mutual-exclusion lock (id is always "bamboo_sync") so a
    scheduled sync and a manual "Run sync now" can never run concurrently -
    see app/services/sync/lock.py. Deliberately its own table with its own
    short-lived, immediately-committed transactions: run_full_sync's own
    session holds a long-running transaction (rolled back entirely for a
    dry run), which would make a lock row created inside that same
    transaction invisible to any other session trying to check it until
    the whole sync finishes - exactly when the check would stop mattering.
    """

    __tablename__ = "sync_locks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str] = mapped_column(String(64), default="")
