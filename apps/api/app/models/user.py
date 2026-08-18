from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class User(UUIDPKMixin, TimestampMixin, Base):
    """
    Canonical portal identity. entra_object_id is the trusted identity after
    first login (FLOW.md §5); email may help pre-match a user but is never
    trusted alone. is_portal_admin is the single global (non-client-scoped)
    role at launch (see FLOW.md §6 revision note) — global admin actions
    must still be independently authorized, not inferred from hidden UI.
    """

    __tablename__ = "users"

    entra_object_id: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    email_normalized: Mapped[str] = mapped_column(String(320), index=True)
    display_name: Mapped[str] = mapped_column(String(256), default="")
    is_portal_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
