from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

STATUS_PENDING = "PENDING"
STATUS_APPROVED = "APPROVED"
STATUS_CONVERTED = "CONVERTED"
STATUS_REJECTED = "REJECTED"


class PortalPreassignment(UUIDPKMixin, TimestampMixin, Base):
    """Approved access intent before first Entra login (FLOW.md §6/§8)."""

    __tablename__ = "portal_preassignments"

    email: Mapped[str] = mapped_column(String(320), index=True)
    email_normalized: Mapped[str] = mapped_column(String(320), index=True)
    intended_role: Mapped[str] = mapped_column(String(32))  # CLIENT_USER | CLIENT_MANAGER | DIJI_CS | DIJI_BP
    client_id_hint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_PENDING)
