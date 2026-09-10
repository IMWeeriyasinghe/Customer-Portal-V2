import uuid

from sqlalchemy import Boolean, ForeignKey, String, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class MailRecipientAllowlist(UUIDPKMixin, TimestampMixin, Base):
    """
    Portal-managed individual recipient addresses that may receive an
    invitation email, in addition to the environment-configured MAIL_ALLOWLIST
    entries (Task: portal-managed email allowlist controls).

    Only exact, normalised (trimmed + lower-cased) email addresses are stored -
    no wildcards, no whole-domain entries. `enabled` is the on/off switch; a
    disabled row is retained for its audit trail but never grants delivery.
    Removing or disabling a row never revokes an invitation that was already
    sent.
    """

    __tablename__ = "mail_recipient_allowlist"

    normalized_email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    note: Mapped[str] = mapped_column(Unicode(500), default="", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
