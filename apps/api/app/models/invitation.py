"""
Portal Invitations (2.3.0). One live record per normalised email - a
resend updates the row in place. Nothing here proves email *delivery*: a
Graph 202 is recorded as ``submitted``, never ``delivered``.

See docs (architecture plan §8) for the full status lifecycle. The
transport that actually sends is ``app/services/mail/transport.py`` -
``null`` (dev default, writes a dev_outbox file, sends nothing) or
``graph`` (behind configuration + an allowlist).
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# --- status lifecycle (req 9's eight states + admin cancel) ---
STATUS_NOT_SENT = "not_sent"
STATUS_READY_TO_SEND = "ready_to_send"
STATUS_ENTRA_UNMATCHED = "entra_unmatched"
STATUS_SUBMITTED = "submitted"
STATUS_SEND_FAILED = "send_failed"
STATUS_RETRIED = "retried"
STATUS_WELCOME_SUBMITTED = "welcome_submitted"
STATUS_FIRST_LOGIN_COMPLETED = "first_login_completed"
STATUS_ACCESS_DISABLED = "access_disabled"
STATUS_REVOKED = "revoked"

INVITATION_STATUSES = (
    STATUS_NOT_SENT,
    STATUS_READY_TO_SEND,
    STATUS_ENTRA_UNMATCHED,
    STATUS_SUBMITTED,
    STATUS_SEND_FAILED,
    STATUS_RETRIED,
    STATUS_WELCOME_SUBMITTED,
    STATUS_FIRST_LOGIN_COMPLETED,
    STATUS_ACCESS_DISABLED,
    STATUS_REVOKED,
)

# Terminal-ish states a resend must refuse without an explicit force.
RESEND_GUARDED_STATUSES = (STATUS_SUBMITTED, STATUS_FIRST_LOGIN_COMPLETED)

# --- delivery lifecycle (separate axis from the invitation-record `status`
# above). `status` tracks the *invitation record* (created / ready / revoked /
# accepted / ...); `delivery_status` tracks whether an actual email was ever
# handed to Microsoft Graph and accepted. A `status` of "submitted"/"retried"
# means only "an attempt was recorded" - `delivery_status` is the field that
# is authoritative about whether mail actually left the building. Migration
# j6f7a8b9c0d1.
DELIVERY_NOT_ATTEMPTED = "not_attempted"
DELIVERY_BLOCKED = "blocked"
DELIVERY_DISABLED = "disabled"
DELIVERY_SENT = "sent"
DELIVERY_FAILED = "failed"

DELIVERY_STATUSES = (
    DELIVERY_NOT_ATTEMPTED,
    DELIVERY_BLOCKED,
    DELIVERY_DISABLED,
    DELIVERY_SENT,
    DELIVERY_FAILED,
)

MATCH_CONFIDENCE = ("oid", "email", "none")
# "not_synced" (2.13.0) is a candidate-list-only status, never written to
# PortalInvitation.match_confidence - see EntraDirectorySyncState below for
# why it exists: distinguishing "we never successfully checked" from "we
# checked and found nothing" so the UI never shows a false None.
ENTRA_MATCH_STATES = ("oid", "email", "not_synced", "none")

WELCOME_NOT_SUBMITTED = "not_submitted"
WELCOME_SUBMITTED = "submitted"


class PortalInvitation(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "portal_invitations"

    email: Mapped[str] = mapped_column(String(320))
    # One live record per email - a resend updates this row in place.
    email_normalized: Mapped[str] = mapped_column(String(320), unique=True, index=True)

    target_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    entra_object_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    entra_tenant_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    match_confidence: Mapped[str] = mapped_column(String(8), default="none", nullable=False)

    # Role / relationships / scope snapshot captured at send time (JSON text).
    intended_context: Mapped[str] = mapped_column(Text, default="", nullable=False)

    status: Mapped[str] = mapped_column(String(32), default=STATUS_NOT_SENT, nullable=False, index=True)
    welcome_state: Mapped[str] = mapped_column(String(16), default=WELCOME_NOT_SUBMITTED, nullable=False)
    first_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    correlation_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    cohort: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)

    sent_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    send_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # A Graph message id - NOT proof of delivery (Graph's sendMail does not
    # return one on 202; kept for a future draft-then-send provider id).
    graph_message_id: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    last_error: Mapped[str] = mapped_column(String(1024), default="", nullable=False)

    # The authoritative delivery-lifecycle fields - see DELIVERY_STATUSES
    # above. `delivery_status` is never "sent" unless the `graph` transport
    # received an HTTP 202; the `null` transport always leaves it "disabled".
    delivery_status: Mapped[str] = mapped_column(
        String(16), default=DELIVERY_NOT_ATTEMPTED, nullable=False, index=True
    )
    delivery_reason: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    b2b_invitation_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    b2b_redeem_url: Mapped[str] = mapped_column(String(1024), default="", nullable=False)


class EntraDirectoryEntry(UUIDPKMixin, TimestampMixin, Base):
    """
    A synced slice of the Entra directory, refreshed by a scheduled Graph
    job / an on-demand "Refresh directory" button. The invitation-candidate
    endpoint joins against this by immutable Object ID + tenant where the
    portal user's ``entra_object_id`` is known; a validated-email match is
    an onboarding fallback only.
    """

    __tablename__ = "entra_directory"

    entra_object_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    upn: Mapped[str] = mapped_column(String(320), default="", nullable=False, index=True)
    # Graph's own displayName - a human-readable name (e.g. "Aaron Hore"),
    # distinct from upn, which for a B2B guest is a synthesized
    # "user_domain.com#EXT#@tenant.onmicrosoft.com" string never fit for
    # display. Falls back to upn only when Graph returns no displayName.
    display_name: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    mail: Mapped[str] = mapped_column(String(320), default="", nullable=False, index=True)
    # Comma-separated proxy addresses / otherMails (NVARCHAR(MAX)).
    other_mails: Mapped[str] = mapped_column(Text, default="", nullable=False)
    user_type: Mapped[str] = mapped_column(String(16), default="", nullable=False)  # Member | Guest
    # "PendingAcceptance" | "Accepted"
    external_state: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    creation_type: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EntraDirectorySyncState(TimestampMixin, Base):
    """
    Single-row status record for the Entra directory sync (2.13.0) - same
    singleton-row-in-an-ordinary-table convention as app/models/sync.py's
    SyncLock. Exists solely to let the matching logic distinguish "this
    directory has never been successfully synced" (entra_match must show
    "not_synced", never a false "none") from "it was synced and this
    person genuinely isn't in it" (a real "none") - and to survive a
    failed sync without losing the last-known-good picture:
    ``last_success_at``/counts are only ever updated on a run that
    completed successfully; ``last_attempted_at``/``last_error`` update on
    every run, success or failure.
    """

    __tablename__ = "entra_directory_sync_state"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    users_retrieved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    removed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


ENTRA_DIRECTORY_SYNC_STATE_ID = "singleton"
