"""
Normalized Client Manager relationships (correction pass - see
docs/integrations/bamboohr/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md). Replaces the assumption
that a client has exactly one manager: a single client can genuinely have
multiple concurrent Client Managers (evidenced live), and the same
manager can apply to multiple employee-client assignments at that
client. `Client.manager_*` scalar columns (if ever added) or any
per-assignment scalar manager field are NEVER authoritative once this
table has rows for a client - these two tables are.
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class ClientManager(UUIDPKMixin, TimestampMixin, Base):
    """
    One row per distinct (client, manager) identity. Identity is by
    normalized email when the source provides one (the only reliable
    de-duplication key - never by name, which can collide or vary in
    spelling); a manager row sourced without an email is never merged
    with any other row by name similarity - it is scoped to its own
    source Client Details row instead (see source_key).
    """

    __tablename__ = "client_managers"

    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    manager_name: Mapped[str] = mapped_column(String(256), default="")
    manager_email: Mapped[str] = mapped_column(String(320), default="")
    manager_email_normalized: Mapped[str] = mapped_column(String(320), default="", index=True)
    manager_phone: Mapped[str] = mapped_column(String(64), default="")
    source: Mapped[str] = mapped_column(String(32), default="BAMBOO_HR")
    # Deterministic identity key - see repositories/client_managers.py for
    # exactly how it's built (email-based when available, else scoped to
    # the originating Client Details row id). Enforced unique at the
    # repository layer, not a DB constraint (same SQLite/Azure SQL
    # portability rationale as UserClientAssignment - see assignment.py).
    source_key: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EmployeeClientAssignmentManager(UUIDPKMixin, TimestampMixin, Base):
    """
    Junction: which ClientManager applies to which specific
    EmployeeClientAssignment. Deliberately many-to-many at the schema
    level (an assignment could in principle have more than one current
    manager relationship) even though today's BambooHR Client Details
    data produces exactly one manager per row - see repositories/
    client_managers.py's own comment on this.
    """

    __tablename__ = "employee_client_assignment_managers"

    employee_client_assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employee_client_assignments.id"), index=True
    )
    client_manager_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client_managers.id"), index=True)
    source: Mapped[str] = mapped_column(String(32), default="BAMBOO_HR")
    source_key: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
