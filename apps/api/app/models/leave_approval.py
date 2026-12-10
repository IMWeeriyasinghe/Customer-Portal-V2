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

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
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

NOTIFY_PENDING = "pending"
NOTIFY_SENT = "sent"
NOTIFY_FAILED = "failed"
NOTIFY_SKIPPED = "skipped"
NOTIFY_BASELINE = "baseline"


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
