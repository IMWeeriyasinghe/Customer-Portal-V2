import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

STATUS_PENDING = "PENDING"
STATUS_APPROVED = "APPROVED"
STATUS_CONVERTED = "CONVERTED"
STATUS_REJECTED = "REJECTED"

# Pre-assignment application mode. Only ADD is honoured this release
# (additive access, i.e. today's behaviour). REPLACE / RESTRICT are
# reserved for a future change and MUST NOT be acted on until then - the
# admin API rejects anything other than ADD.
MODE_ADD = "ADD"
MODE_REPLACE = "REPLACE"
MODE_RESTRICT = "RESTRICT"
SUPPORTED_MODES = (MODE_ADD,)

# Provenance of the pre-assignment row itself.
SOURCE_ADMIN = "ADMIN"
SOURCE_DEV_SEED = "DEV_SEED"


class PortalPreassignment(UUIDPKMixin, TimestampMixin, Base):
    """Approved access intent before first Entra login (FLOW.md §6/§8)."""

    __tablename__ = "portal_preassignments"

    email: Mapped[str] = mapped_column(String(320), index=True)
    email_normalized: Mapped[str] = mapped_column(String(320), index=True)
    intended_role: Mapped[str] = mapped_column(String(32))  # CLIENT_USER | CLIENT_MANAGER | DIJI_CS | PORTAL_ADMIN
    client_id_hint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_PENDING)
    mode: Mapped[str] = mapped_column(String(16), default=MODE_ADD, nullable=False)
    # Conversion provenance - set exactly once when the intent is
    # activated on login (app/services/provisioning.py). A CONVERTED row is
    # never silently reset to PENDING by an ordinary "create" - an admin
    # must explicitly reopen it (PATCH status=PENDING).
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    converted_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default=SOURCE_ADMIN, nullable=False)
