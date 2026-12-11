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
    # for the same real person - see docs/integrations/bamboohr/BAMBOO_MAPPING.md).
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
    # BambooHR "Preferred Name" (GET /employees/directory -> preferredName;
    # NOT custom-report field 1358, which is empty for every employee in
    # this tenant - see docs/integrations/bamboohr/BAMBOO_MAPPING.md). A first-name substitute /
    # nickname, not a full name. Blank when BambooHR has none. Consumed only
    # through app/services/display_name.py::resolve_display_name - never
    # used for identity, lookup, matching, dedup, or authorization.
    preferred_name: Mapped[str] = mapped_column(String(128), default="")
    # Resolved presentation name (resolve_display_name output): a two-part
    # Preferred Name verbatim, else "Preferred Last", else legal
    # "First Last", else a safe fallback. Never blank for a real synced
    # employee; "" only means "nothing resolved yet".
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
    # see docs/integrations/bamboohr/BAMBOO_MAPPING.md's Reports To / Diji BP section and
    # docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md). Never used to grant access
    # on its own - an admin-approved relationship (portal or a future
    # authorized BambooHR-derived preassignment) is still required.
    manager_bamboo_id: Mapped[str] = mapped_column(String(32), default="")
    # The supervisor's own ordinary Company Employee Number (BambooHR
    # "employeeNumber" on the SUPERVISOR's employee record - never a
    # special "manager number" field, since none exists; a manager is
    # just another Dijital Team employee). Resolved the same way as
    # manager_name/manager_email: via manager_bamboo_id -> the
    # supervisor's own employee_number, never derived from or equal to
    # manager_bamboo_id itself. See docs/integrations/bamboohr/BAMBOO_MAPPING.md.
    manager_employee_number: Mapped[str] = mapped_column(String(32), default="")
    manager_name: Mapped[str] = mapped_column(String(256), default="")
    manager_email: Mapped[str] = mapped_column(String(320), default="")
    # Explicit, normalized platform-level lifecycle state - a genuinely
    # separate concept from Client.classification (Dijital Team/Internal
    # Bench/external/needs_review), which is about WHICH CLIENT an
    # employee belongs to, never about whether they've started yet. See
    # app/services/employment_lifecycle.py for the full state machine and
    # eligibility rule. Only ACTIVE and FUTURE_STARTER rows are ever
    # actually persisted (the active-employees-only architecture still
    # excludes ordinary INACTIVE/UNKNOWN employees from platform
    # persistence entirely - this column exists so a persisted row can
    # state honestly which of the two eligible states it's in, and so a
    # confirmed future starter is never confused with (or displayed
    # identically to) a genuinely active employee with missing fields).
    employment_lifecycle_state: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)
    # BambooHR employee Department (custom-report field "4"), stored verbatim
    # (v2.28.0, CP-02). NULL = not yet synced since the column was added -
    # treated as NOT confirmed Front of House (fail-closed) by
    # app/services/employee_eligibility.py, the only place the Back of
    # House rule lives. Never confused with Client.classification.
    department: Mapped[str | None] = mapped_column(String(256), nullable=True, default=None)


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
    # client_manager_name/_email/_phone (the raw, per-row Client Details
    # text fields) were REMOVED here (schema cleanup) - they were a
    # denormalized duplicate of data the normalized Client Manager
    # relationship already owns (app/models/client_manager.py's
    # ClientManager + EmployeeClientAssignmentManager junction, populated
    # from the exact same BambooHR Client Details row during sync - see
    # app/services/sync/stages.py's sync_employee_client_assignments_stage).
    # Client info for this assignment is read via client_id -> Client;
    # the actual Client Manager USER relationship comes from the portal's
    # UserClientAssignment(CLIENT_MANAGER) model, never from raw text
    # columns here. Never re-add a duplicate text copy of this data.
    #
    # Also per-client-engagement in BambooHR's own data model (Client
    # Details table columns), not employee-level - see docs/integrations/bamboohr/BAMBOO_MAPPING.md.
    work_pattern: Mapped[str] = mapped_column(String(256), default="")
    public_holiday_calendar: Mapped[str] = mapped_column(String(256), default="")
