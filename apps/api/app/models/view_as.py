import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

TARGET_KIND_PROVISIONED = "PROVISIONED"
TARGET_KIND_PROSPECTIVE = "PROSPECTIVE"


class ViewAsSession(UUIDPKMixin, TimestampMixin, Base):
    """
    Server-side admin view-as lifecycle (FLOW.md §5). The authenticated
    actor is always actor_user_id; target_user_id is the effective scope
    granted for the session's duration. Never grants write beyond admin
    policy, and is always visible in the UI while active.

    Two kinds (target_kind), added for the pre-login preview feature:
    - PROVISIONED (the original, still the default): target_user_id is a
      real `users` row - get_effective_user() resolves it directly.
    - PROSPECTIVE: target_user_id is NULL; prospective_email_normalized
      identifies a legitimate Business Partner/Client Manager/pre-assigned
      identity that has never signed in. get_scope() computes their scope
      directly from source relationships
      (app/services/derived_access.py::compute_prospective_scope) rather
      than from a `users` row or derived_access_grants - nothing is ever
      written to either table by a prospective session. Enforced in
      application code (this codebase's existing convention - no DB-level
      CHECK/partial-unique trick): exactly one of target_user_id /
      prospective_email_normalized is set, matching target_kind.
    """

    __tablename__ = "view_as_sessions"

    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    target_kind: Mapped[str] = mapped_column(String(16), default=TARGET_KIND_PROVISIONED, nullable=False)
    prospective_email_normalized: Mapped[str | None] = mapped_column(String(320), nullable=True)
    prospective_display_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    reason: Mapped[str] = mapped_column(String(512))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Session-binding (UAT Round 3 §6): the raw key is generated once,
    # returned to the initiating browser only, and never stored or logged
    # - only its SHA-256 hash lives here (app/services/view_as_security.py).
    # A request must present the matching raw key (X-View-As-Session
    # header) for the effective-scope substitution to apply, so starting
    # View-As in one tab/device never silently affects the same admin's
    # other concurrent sessions.
    session_key_hash: Mapped[str] = mapped_column(String(64), index=True)
    # Time-limited: get_effective_user() treats a session past this as
    # inactive and auto-exits it (recording an audit event) the next time
    # it's consulted - never silently lingers active forever.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # How the session ended, for audit clarity - "admin" (explicit Exit
    # View) or "expired" (lazily detected on first use past expires_at).
    # Blank while still active.
    ended_reason: Mapped[str] = mapped_column(String(16), default="")
