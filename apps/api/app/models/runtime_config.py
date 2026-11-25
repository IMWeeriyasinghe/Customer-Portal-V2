"""
Portal runtime configuration table (v2.25.0).

Stores DB-backed runtime settings that must not require an app restart to
change, keyed by (config_key, environment). Values are JSON.

Well-known keys (see app/services/runtime_config.py):
  hubspot_default_owner         -> {"owner_id": "123456", "owner_name": "Jane Smith"} | null
  merchandise_notification_recipients ->
      {"to": ["cs@dijitalteam.com"], "cc": [], "initialized": true}
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class PortalRuntimeConfig(Base):
    __tablename__ = "portal_runtime_config"

    config_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    environment: Mapped[str] = mapped_column(String(32), primary_key=True)
    # JSON value: dict, list, str, int, bool, or null.
    value: Mapped[str] = mapped_column(Unicode(4000), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
