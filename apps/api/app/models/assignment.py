import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# assignment_type values
CLIENT_USER = "CLIENT_USER"
CLIENT_MANAGER = "CLIENT_MANAGER"
DIJI_CS = "DIJI_CS"
ASSIGNMENT_TYPES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS)

# manager_scope values (only meaningful when assignment_type == CLIENT_MANAGER)
CLIENT_WIDE = "CLIENT_WIDE"
TEAM_SCOPED = "TEAM_SCOPED"

STATUS_ACTIVE = "ACTIVE"
STATUS_REVOKED = "REVOKED"

# Relationship source (role/relationship/source separation - see
# docs/ROLE_RELATIONSHIP_ARCHITECTURE.md). Confirmed by repo investigation:
# every portal-relationship table (UserClientAssignment,
# ManagerEmployeeAssignment, EmployeeBPAssignment) is 100% portal-created
# today - BambooHR sync never writes to any of them (docs/BAMBOO_MAPPING.md's
# authorization-boundary statement). SOURCE_BAMBOO_HR exists so a future,
# separately-authorized import path (see the "open questions" in
# docs/ROLE_RELATIONSHIP_ARCHITECTURE.md) has somewhere real to write to -
# it is not produced by any code path yet.
SOURCE_BAMBOO_HR = "BAMBOO_HR"
SOURCE_PORTAL = "PORTAL"
SOURCE_SYSTEM = "SYSTEM"
SOURCE_LEGACY_MIGRATION = "LEGACY_MIGRATION"
RELATIONSHIP_SOURCES = (SOURCE_BAMBOO_HR, SOURCE_PORTAL, SOURCE_SYSTEM, SOURCE_LEGACY_MIGRATION)


class UserClientAssignment(UUIDPKMixin, TimestampMixin, Base):
    """
    Client User / Client Manager / Diji CS relationship (FLOW.md §5-6).
    Uniqueness of the ACTIVE relationship per (user, client, assignment_type)
    is enforced at the repository/service layer (see
    app/repositories/assignments.py) rather than a DB-level partial unique
    index, since this launch schema targets both SQLite (dev/test) and
    Azure SQL (prod) and the two dialects express filtered uniqueness
    differently; revisit as a dialect-specific migration if needed.
    """

    __tablename__ = "user_client_assignments"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    assignment_type: Mapped[str] = mapped_column(String(32))
    manager_scope: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Role/relationship/source separation - see
    # docs/ROLE_RELATIONSHIP_ARCHITECTURE.md. Every row today is
    # SOURCE_PORTAL (confirmed by investigation - BambooHR sync never
    # writes here); this column exists so that fact is an explicit,
    # queryable record rather than only true "by convention".
    source: Mapped[str] = mapped_column(String(32), default=SOURCE_PORTAL, nullable=False)
    # Optional effective-dating, independent of status/revoked_at - lets a
    # grant be scheduled for a future start or a known end without an
    # admin having to remember to revoke it manually. Both nullable/unset
    # by default (an assignment with no dates is simply "active until
    # revoked", today's existing behavior, unchanged).
    effective_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_end: Mapped[date | None] = mapped_column(Date, nullable=True)


class ManagerEmployeeAssignment(UUIDPKMixin, TimestampMixin, Base):
    """Explicit team member for a TEAM_SCOPED Client Manager relationship."""

    __tablename__ = "manager_employee_assignments"

    user_client_assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_client_assignments.id"), index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default=SOURCE_PORTAL, nullable=False)
    effective_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Previously absent (confirmed by investigation) - every other
    # relationship table has at least revoked_at; this one had no actor
    # attribution at all beyond the out-of-band audit_events log.
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class EmployeeBPAssignment(UUIDPKMixin, TimestampMixin, Base):
    """
    Diji BP-to-employee relationship. Whether one employee may have more
    than one simultaneously active Diji BP is an explicitly open business
    decision (FLOW.md §17/§604) - nothing in this model enforces
    single-BP-per-employee, and this pass does not add that enforcement
    (it would be inventing a business rule the repo itself documents as
    undecided).
    """

    __tablename__ = "employee_bp_assignments"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default=SOURCE_PORTAL, nullable=False)
    effective_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
