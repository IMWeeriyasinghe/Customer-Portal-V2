"""
Audit-retention configuration (Phase 7 - policy + hot-path only).

Single row per database (``id`` is always "singleton" - mirrors
``DerivedAccessConfig`` / ``SyncLock``). Holds the *hot* (searchable-in-portal)
window per audit class and the archive toggle/destination for the LATER
archival phase. No archive or purge job runs against this row yet - see
docs/operations/AUDIT_RETENTION.md. A physical audit-row delete is never performed by
this system in this phase.
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin

SINGLETON_ID = "singleton"

# Defaults = the approved baseline policy (docs/operations/AUDIT_RETENTION.md):
# authentication/session events 12 months hot; administrative/access changes
# 12 months hot; operational execution results 6 months hot. Cold windows are
# ADDITIONAL time beyond the hot window before a row becomes purge-eligible.
DEFAULT_AUTH_HOT_DAYS = 365
DEFAULT_ADMIN_HOT_DAYS = 365
DEFAULT_OPERATIONAL_HOT_DAYS = 180
DEFAULT_AUTH_COLD_DAYS = 365          # +12 months
DEFAULT_ADMIN_COLD_DAYS = 2190       # +6 years
DEFAULT_OPERATIONAL_COLD_DAYS = 180  # +6 months


class AuditRetentionConfig(TimestampMixin, Base):
    __tablename__ = "audit_retention_config"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    auth_hot_days: Mapped[int] = mapped_column(Integer, default=DEFAULT_AUTH_HOT_DAYS, nullable=False)
    admin_hot_days: Mapped[int] = mapped_column(Integer, default=DEFAULT_ADMIN_HOT_DAYS, nullable=False)
    operational_hot_days: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_OPERATIONAL_HOT_DAYS, nullable=False
    )
    auth_cold_days: Mapped[int] = mapped_column(Integer, default=DEFAULT_AUTH_COLD_DAYS, nullable=False)
    admin_cold_days: Mapped[int] = mapped_column(Integer, default=DEFAULT_ADMIN_COLD_DAYS, nullable=False)
    operational_cold_days: Mapped[int] = mapped_column(
        Integer, default=DEFAULT_OPERATIONAL_COLD_DAYS, nullable=False
    )
    # The archive+purge job writes cold storage + physically deletes verified
    # archived rows ONLY when this is on. Default off. A row is never deleted
    # unless it is (a) past hot+cold for its class, (b) written and
    # checksum-verified into an archive run, and (c) not under an active hold.
    cold_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    archive_destination: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    last_archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
