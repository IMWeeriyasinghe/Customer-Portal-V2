"""
Team Member Leave Approval ledgers (v2.28.0, CP-03).

BambooHR remains the single source of truth for a leave request's status.
These two tables only record what the Customer Portal itself did:

* ``leave_approval_decisions`` - every decision a portal user submitted and
  its lifecycle (submitting -> confirmed | failed | unknown -> superseded).
  ``active_key`` equals the leave request id while a decision is in flight
  (submitting / unknown) and is NULL otherwise; its UNIQUE index (NULLs are
  distinct in SQLite and, via a filtered index, in Azure SQL) guarantees at
  most one in-flight decision per request without blocking later recovery.
  Attribution of a BambooHR outcome to a portal user is ONLY ever made from
  a row here - never from BambooHR's lastChangedByUserId alone.
* ``leave_approval_notifications`` - one row per (request, recipient,
  request_version); the UNIQUE constraint prevents duplicate emails across
  repeated syncs. ``status`` 'baseline' marks requests that already existed
  when notifications were first enabled (recorded, never emailed).
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

DECISION_APPROVE = "approve"
DECISION_REJECT = "reject"
DECISIONS = (DECISION_APPROVE, DECISION_REJECT)

STATE_SUBMITTING = "submitting"
STATE_CONFIRMED = "confirmed"
STATE_FAILED = "failed"
STATE_UNKNOWN = "unknown"
STATE_SUPERSEDED = "superseded"
ACTIVE_STATES = (STATE_SUBMITTING, STATE_UNKNOWN)

# Who caused the outcome - recorded SEPARATELY from whether the outcome
# (BambooHR's final status) is confirmed. "portal" only when BambooHR gave a
# definitive 2xx to this row's own POST, or the live request carries this
# row's unique portal reference in its manager note; "unconfirmed" when the
# final status matches but neither proof exists. Never inferred from
# BambooHR's lastChangedByUserId.
ATTRIBUTION_PORTAL = "portal"
ATTRIBUTION_UNCONFIRMED = "unconfirmed"

# v2.29.0 approval origin (who/where the decision was MADE), kept separately
# from the sync source. "customer_portal" comes only from this ledger (a
# portal row with actor_attribution "portal"); "bamboohr" only from positive
# evidence recorded in LeaveExternalDecision; everything else "unverified".
ORIGIN_CUSTOMER_PORTAL = "customer_portal"
ORIGIN_BAMBOOHR = "bamboohr"
ORIGIN_UNVERIFIED = "unverified"
ORIGINS = (ORIGIN_CUSTOMER_PORTAL, ORIGIN_BAMBOOHR, ORIGIN_UNVERIFIED)

# Synthetic DEV acceptance-test data (v2.29.0): every synthetic BambooHR id
# carries this prefix and is only ever handled by the simulated client.
SYNTHETIC_PREFIX = "SYN-"

# v2.30.0: how the approver name/email snapshot on a ledger row came to be.
# "captured" - from the authenticated human actor before the BambooHR call
# (verified snapshot). "backfilled" - copied from the CURRENT users record
# by migration ae4f5a6b7c83 for pre-v2.29.0 rows: NOT a verified snapshot
# of who the actor was at decision time. "synthetic" - seeded test data.
SNAPSHOT_CAPTURED = "captured"
SNAPSHOT_BACKFILLED = "backfilled"
SNAPSHOT_SYNTHETIC = "synthetic"

NOTIFY_PENDING = "pending"
NOTIFY_SENT = "sent"
NOTIFY_FAILED = "failed"
NOTIFY_SKIPPED = "skipped"
NOTIFY_BASELINE = "baseline"
# Presentation of the stored email statuses (v2.31.0): "pending" is queued
# (attempts > 0 means a retry is queued), "sending" is claimed by the
# processor, "sent" means ACCEPTED by the mail transport (not proof of
# delivery), "skipped" is suppressed (reason in last_error).
NOTIFY_SENDING = "sending"
NOTIFY_SUPPRESSED = NOTIFY_SKIPPED
EMAIL_STATUS_LABELS = {
    NOTIFY_PENDING: "queued",
    NOTIFY_SENDING: "sending",
    NOTIFY_SENT: "accepted_by_transport",
    NOTIFY_FAILED: "failed",
    NOTIFY_SKIPPED: "suppressed",
    NOTIFY_BASELINE: "baseline",
}

# v2.31.0 in-app inbox resolutions (``LeaveApprovalInboxItem.resolution``).
RESOLVED_APPROVED = "approved"
RESOLVED_REJECTED = "rejected"
RESOLVED_CANCELLED = "cancelled"
RESOLVED_SUPERSEDED_VERSION = "request_changed"
RESOLVED_NO_LONGER_ELIGIBLE = "no_longer_eligible"


class LeaveApprovalDecision(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "leave_approval_decisions"

    leave_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_requests.id"), index=True)
    # Unique while in flight; NULL once terminal (see module docstring).
    active_key: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    bamboo_request_id: Mapped[str] = mapped_column(String(64), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    # The client context the approver acted under (NULL for a Super
    # Administrator acting globally).
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clients.id"), nullable=True, index=True)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # "client_user" | "client_manager" | "derived_client_manager" | "super_administrator"
    actor_authority: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(1024), default="")
    request_version: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(16), index=True)
    bamboo_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_category: Mapped[str] = mapped_column(String(64), default="")
    confirmed_bamboo_status: Mapped[str] = mapped_column(String(32), default="")
    correlation_id: Mapped[str] = mapped_column(String(64), index=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "" (not established) | "portal" | "unconfirmed" - see ATTRIBUTION_*.
    actor_attribution: Mapped[str] = mapped_column(String(16), default="")
    # Ambiguous-outcome reconciliation evidence (see
    # app/services/leave_approval.py "Reconciliation policy"): spaced reads
    # that still showed the request as requested at the same version.
    pending_version: Mapped[str] = mapped_column(String(64), default="")
    pending_reads: Mapped[int] = mapped_column(Integer, default=0)
    pending_sync_reads: Mapped[int] = mapped_column(Integer, default=0)
    last_pending_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # v2.29.0 provenance SNAPSHOT, captured from the authenticated human
    # actor BEFORE the BambooHR call and never updated afterwards: a later
    # rename / email change of the user does not rewrite history.
    origin: Mapped[str] = mapped_column(String(16), default=ORIGIN_CUSTOMER_PORTAL)
    actor_name: Mapped[str] = mapped_column(String(255), default="")
    actor_email: Mapped[str] = mapped_column(String(320), default="")
    # Technical integration identity BambooHR recorded for the change
    # (status.lastChangedByUserId) - NEVER presented as the human approver.
    integration_actor: Mapped[str] = mapped_column(String(64), default="")
    # v2.30.0 - see SNAPSHOT_*. Never rewritten after insert.
    actor_snapshot_source: Mapped[str] = mapped_column(String(16), default=SNAPSHOT_CAPTURED)


class LeaveExternalDecision(UUIDPKMixin, TimestampMixin, Base):
    """v2.29.0: a final status (approved / denied) the sync OBSERVED in
    BambooHR that this portal's ledger did not verifiably cause. Append-only;
    ``dedupe_key`` (request id + status + BambooHR updated timestamp) makes
    repeated syncs idempotent while a later re-decision gets a new row."""

    __tablename__ = "leave_external_decisions"

    leave_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_requests.id"), index=True)
    bamboo_request_id: Mapped[str] = mapped_column(String(64), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(32))
    bamboo_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True)
    # "bamboohr" (positive evidence) | "unverified".
    origin: Mapped[str] = mapped_column(String(16))
    # BambooHR user id of the LAST status change (integration identity).
    integration_actor: Mapped[str] = mapped_column(String(64), default="")
    # Resolved from BambooHR's /meta/users ONLY when origin is "bamboohr".
    approver_name: Mapped[str] = mapped_column(String(255), default="")
    approver_email: Mapped[str] = mapped_column(String(320), default="")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set once the audit event is written (needs a real actor - see service).
    audited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LeaveApprovalNotification(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "leave_approval_notifications"
    __table_args__ = (
        UniqueConstraint(
            "leave_request_id", "recipient_user_id", "request_version", name="uq_leave_notif_req_rcpt_ver"
        ),
    )

    leave_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_requests.id"), index=True)
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    request_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(512), default="")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LeaveApprovalInboxItem(UUIDPKMixin, TimestampMixin, Base):
    """v2.31.0 in-app leave approval notification - one per (request,
    approver, request_version), independent of the email ledger above.

    Durable per-user read state (works across devices). Reading never
    changes the leave request. ``resolved_at`` / ``resolution`` are set once
    the request stops being actionable (decided by anyone - in the portal or
    natively in BambooHR - cancelled, or amended into a new version, which
    gets its own fresh item). ``baseline`` items existed when the inbox was
    first activated: recorded as already read so activation never floods
    approvers with "new" indicators."""

    __tablename__ = "leave_approval_inbox"
    __table_args__ = (
        UniqueConstraint(
            "leave_request_id", "recipient_user_id", "request_version", name="uq_leave_inbox_req_rcpt_ver"
        ),
    )

    leave_request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_requests.id"), index=True)
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    request_version: Mapped[str] = mapped_column(String(64))
    baseline: Mapped[bool] = mapped_column(Boolean, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    resolution: Mapped[str] = mapped_column(String(32), default="")
