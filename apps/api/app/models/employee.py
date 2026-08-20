import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class Employee(UUIDPKMixin, TimestampMixin, Base):
    """One record per Bamboo employee (FLOW.md §21: one employee, one record)."""

    __tablename__ = "employees"

    # BambooHR's own internal record id (the "id" field on every BambooHR
    # endpoint - GET /employees/{id}, custom-report rows, etc.) - the
    # stable key this platform upserts/looks up employees by. Distinct
    # from employee_number below: two different BambooHR identifiers
    # that must never be conflated or used interchangeably (confirmed
    # concretely, e.g. bamboo_employee_id "366" / employee_number "239"
    # for the same real person - see docs/BAMBOO_MAPPING.md).
    bamboo_employee_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # The company-assigned "Employee Number" (BambooHR standard field
    # "employeeNumber" - a human-facing payroll/HR identifier, NOT a
    # BambooHR record id and NOT usable to look up or match an employee
    # via the BambooHR API). Never used as a lookup/match key anywhere in
    # this codebase - bamboo_employee_id remains the sole identity key.
    # Blank when BambooHR has no employee number configured for a given
    # employee (never guessed/derived from bamboo_employee_id). Indexed
    # (non-unique - see the migration's own note on why not a hard
    # uniqueness constraint yet) for fast employee-number search/lookup.
    employee_number: Mapped[str] = mapped_column(String(32), default="", index=True)
    first_name: Mapped[str] = mapped_column(String(128), default="")
    last_name: Mapped[str] = mapped_column(String(128), default="")
    display_name: Mapped[str] = mapped_column(String(256), default="")
    work_email: Mapped[str] = mapped_column(String(320), default="")
    mobile_phone: Mapped[str] = mapped_column(String(64), default="")
    job_title: Mapped[str] = mapped_column(String(256), default="")
    status: Mapped[str] = mapped_column(String(32), default="Active")
    photo_url: Mapped[str] = mapped_column(String(1024), default="")
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    hire_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Employee-level convenience mirror of the PRIMARY (first) current
    # client assignment's work_pattern/public_holiday_calendar - these
    # fields are genuinely per-client-engagement in BambooHR's own data
    # model (see EmployeeClientAssignment below, the authoritative
    # per-assignment values), kept here too only so existing single-client
    # display surfaces don't need to change; a multi-client employee's
    # per-client values may differ and are only fully correct on the
    # assignment row.
    work_pattern: Mapped[str] = mapped_column(String(256), default="")
    public_holiday_calendar: Mapped[str] = mapped_column(String(256), default="")
    # Reports To / Diji BP identity (BambooHR Job Information "Reports To"
    # / supervisorEId - NOT the Client Details "Manager" fields, which are
    # per-client-engagement and live on EmployeeClientAssignment instead;
    # see docs/BAMBOO_MAPPING.md's Reports To / Diji BP section and
    # docs/ROLE_RELATIONSHIP_ARCHITECTURE.md). Never used to grant access
    # on its own - an admin-approved relationship (portal or a future
    # authorized BambooHR-derived preassignment) is still required.
    manager_bamboo_id: Mapped[str] = mapped_column(String(32), default="")
    # The supervisor's own ordinary Company Employee Number (BambooHR
    # "employeeNumber" on the SUPERVISOR's employee record - never a
    # special "manager number" field, since none exists; a manager is
    # just another Dijital Team employee). Resolved the same way as
    # manager_name/manager_email: via manager_bamboo_id -> the
    # supervisor's own employee_number, never derived from or equal to
    # manager_bamboo_id itself. See docs/BAMBOO_MAPPING.md.
    manager_employee_number: Mapped[str] = mapped_column(String(32), default="")
    manager_name: Mapped[str] = mapped_column(String(256), default="")
    manager_email: Mapped[str] = mapped_column(String(320), default="")


class EmployeeClientAssignment(UUIDPKMixin, TimestampMixin, Base):
    """
    Current and historical employee-client relationship. History is
    preserved via status/effective-date, never a hard delete (FLOW.md §10).
    source_key is the idempotent Bamboo Client-Details source key used by
    Gate 3 sync upserts.
    """

    __tablename__ = "employee_client_assignments"

    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    source_key: Mapped[str] = mapped_column(String(256), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="CURRENT")  # CURRENT | CLOSED
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Per-CLIENT-ENGAGEMENT Client Manager identity (BambooHR Client
    # Details table, one set of values per row/assignment - confirmed by
    # legacy mapping evidence that this is assignment-level, not
    # employee-level: the same employee can have a different Client
    # Manager at each concurrent client). Never used to grant Client
    # Manager access on its own - see docs/ROLE_RELATIONSHIP_ARCHITECTURE.md.
    client_manager_name: Mapped[str] = mapped_column(String(256), default="")
    client_manager_email: Mapped[str] = mapped_column(String(320), default="")
    client_manager_phone: Mapped[str] = mapped_column(String(64), default="")
    # Also per-client-engagement in BambooHR's own data model (Client
    # Details table columns), not employee-level - see docs/BAMBOO_MAPPING.md.
    work_pattern: Mapped[str] = mapped_column(String(256), default="")
    public_holiday_calendar: Mapped[str] = mapped_column(String(256), default="")
