import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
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


class ManagerEmployeeAssignment(UUIDPKMixin, TimestampMixin, Base):
    """Explicit team member for a TEAM_SCOPED Client Manager relationship."""

    __tablename__ = "manager_employee_assignments"

    user_client_assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_client_assignments.id"), index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmployeeBPAssignment(UUIDPKMixin, TimestampMixin, Base):
    """Diji BP-to-employee relationship. Launch default: one active BP per employee (FLOW.md §17)."""

    __tablename__ = "employee_bp_assignments"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ACTIVE)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
