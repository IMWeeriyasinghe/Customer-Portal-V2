"""
Merchandise fulfilment stage transitions (v2.25.0).

Each row records a single stage change observed by the HubSpot sync,
keyed on the merchandise request and the stage transitioned to.
from_stage=NULL marks the first observation (baseline establishment) and
does NOT trigger a customer notification.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import UUIDPKMixin


class MerchandiseStageTransition(UUIDPKMixin, Base):
    __tablename__ = "merchandise_stage_transitions"
    __table_args__ = (Index("ix_mst_request_id", "request_id"),)

    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("merchandise_requests.id"), nullable=False)
    # NULL = first observed stage (baseline; no customer notification).
    from_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    to_stage_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # hs_lastmodifieddate from HubSpot, if available.
    hubspot_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
