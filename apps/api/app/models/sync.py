from datetime import datetime

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class SyncRun(UUIDPKMixin, TimestampMixin, Base):
    """
    One integration execution. step_results carries per-stage detail
    (counts, status, sanitized failure) as structured JSON — folded from a
    separate sync_steps table for the initial release (FLOW.md §6 revision
    note); split out later only if independent per-stage retry/query is
    required.
    """

    __tablename__ = "sync_runs"

    correlation_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")  # RUNNING | SUCCESS | FAILED
    mode: Mapped[str] = mapped_column(String(16), default="DRY_RUN")  # DRY_RUN | LIVE
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    step_results: Mapped[dict] = mapped_column(JSON, default=dict)
    sanitized_error: Mapped[str] = mapped_column(String(2000), default="")
