from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class Client(UUIDPKMixin, TimestampMixin, Base):
    """Canonical client. source_key is the stable Bamboo/client-source identifier (unique where present)."""

    __tablename__ = "clients"

    name: Mapped[str] = mapped_column(String(256))
    name_normalized: Mapped[str] = mapped_column(String(256), index=True)
    source_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    # Internal Bench is explicitly NOT an ordinary external client: an
    # employee with no real Client Details row lands here instead of being
    # silently unassigned. Authorization (app/services/scope.py) must
    # treat this flag as a hard boundary - CLIENT_USER/CLIENT_MANAGER
    # (external, client-side roles) never see a bench-flagged client even
    # if a relationship to it somehow exists; DIJI_CS/Portal Admin
    # (internal Dijital Team roles) are unaffected by this flag.
    is_internal_bench: Mapped[bool] = mapped_column(default=False, nullable=False)
