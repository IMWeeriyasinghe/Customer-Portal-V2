import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class Employee(UUIDPKMixin, TimestampMixin, Base):
    """One record per Bamboo employee (FLOW.md §21: one employee, one record)."""

    __tablename__ = "employees"

    bamboo_employee_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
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
    work_pattern: Mapped[str] = mapped_column(String(256), default="")
    public_holiday_calendar: Mapped[str] = mapped_column(String(256), default="")
    # Informational only (Client Details table on the Bamboo side) - never
    # used to grant Client Manager access or any relationship on its own;
    # an admin must explicitly create a UserClientAssignment for that.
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
