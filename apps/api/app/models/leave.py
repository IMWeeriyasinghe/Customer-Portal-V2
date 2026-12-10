import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class LeaveType(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "leave_types"

    bamboo_type_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    units: Mapped[str] = mapped_column(String(32), default="hours")


class LeaveBalanceSnapshot(UUIDPKMixin, TimestampMixin, Base):
    """Time-stamped employee/client/type balance. Retains source unit (FLOW.md §6/§8)."""

    __tablename__ = "leave_balance_snapshots"

    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clients.id"), nullable=True, index=True)
    leave_type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_types.id"), index=True)
    as_of_date: Mapped[date] = mapped_column(Date, index=True)
    balance: Mapped[float] = mapped_column(Numeric(10, 2))
    used_year_to_date: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    units: Mapped[str] = mapped_column(String(32), default="hours")
    # BambooHR accrual metrics, same unit as `balance`. NULL = not supplied
    # by BambooHR / not yet synced - never a fabricated 0.
    time_accrued: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    available_balance: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    time_scheduled: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    adjustments: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    balance_effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    retrieved_at:Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LeaveRequest(UUIDPKMixin, TimestampMixin, Base):
    """Unique Bamboo request; employee/client/type/status/dates/amount/unit (FLOW.md §6)."""

    __tablename__ = "leave_requests"

    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clients.id"), nullable=True, index=True)
    leave_type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("leave_types.id"), index=True)
    bamboo_request_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[float] = mapped_column(Numeric(10, 2))
    units: Mapped[str] = mapped_column(String(32), default="hours")
    # v2.28.0 Team Member Leave Approval metadata (all nullable - NULL means
    # "not supplied by this sync", never a fabricated value).
    # BambooHR "created"/"updated" (UTC). bamboo_updated_at doubles as the
    # stale-write guard: a sync never overwrites a row with an OLDER updated.
    bamboo_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bamboo_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # BambooHR status.lastChangedByUserId (a BambooHR USER id, not an employee id).
    bamboo_last_changed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # BambooHR actions.approve / actions.bypass for the integration user.
    approve_action: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    bypass_action: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Opaque version token (sha256 of updated + dates + amount + units + type +
    # status) - the reviewed version a decision must match.
    request_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
