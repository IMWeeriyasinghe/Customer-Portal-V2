"""
Application-session lifecycle log (Phase 6).

ONE row per application session, not per request. Established on an
authenticated request when no active row already matches this user +
(Entra ``sid`` claim, when present, else a coarse client fingerprint within a
recency window); multiple browser tabs share one row. ``last_seen_at`` is
updated at most every ``SESSION_TOUCH_INTERVAL`` - never a per-request write
and never a heartbeat endpoint.

Never stores a token, secret, raw IP or full user-agent - only a one-way
salted hash of (user-agent + IP prefix). Browser-close is explicitly NOT
detectable; ``ended_reason='idle'`` is the honest approximation applied by a
lazy sweep on the user's next sign-in.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin, utcnow


class UserSession(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user_id_started_at", "user_id", "started_at"),
        Index("ix_user_sessions_entra_session_id", "entra_session_id"),
        Index("ix_user_sessions_user_id_ended_at", "user_id", "ended_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "logout" | "expired" | "superseded" | "idle"
    ended_reason: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    environment: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    # "entra" | "dev"
    auth_method: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    # The token's 'sid' claim if present (NOT the token). "" when absent.
    entra_session_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    # sha256(user-agent + first IP octets)[:64]. No raw PII.
    client_fingerprint: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    # How the row was last established/refreshed:
    #   "interactive"    - a claim-backed interactive sign-in (auth_time trusted)
    #   "portal_session" - a hint-only establishment (no trusted auth_time/sid)
    #   "reauth"         - a newer auth_time superseded a prior open row
    #   "renew"          - a silent token renewal touched this row
    #   "dev"            - the dev-auth path
    auth_event: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    # The auth instant this row corresponds to (the 'auth_time' claim when it
    # can be trusted). A newer value for the same session key => a new sign-in.
    last_auth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Silent renewals observed against this row - never an audited sign-in.
    renewal_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
