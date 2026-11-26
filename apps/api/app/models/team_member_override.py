"""
BambooHR Team Defaults with Portal Add/Hide Overrides (v2.7.0).

Portal-added membership is NOT a new concept - it is the existing
ManagerEmployeeAssignment row (app/models/assignment.py), already unioned
into the TEAM_SCOPED branch of app/services/scope.py::compute_scope().
What was missing is a way to *exclude* ("hide") a BambooHR-derived team
member from one specific Team-scoped Client Manager's portal view without
touching BambooHR and without affecting any other manager who might also
see that same employee.

TeamMemberExclusion is that missing piece: one mutable row per
(user_client_assignment_id, employee_id) pair, scoped strictly to a single
TEAM_SCOPED Client Manager relationship. Hiding sets status=ACTIVE
(the exclusion is in force); restoring sets status=RESTORED (history is
kept, never deleted, so "who hid/restored what and when" survives for
audit purposes). A plain, non-partial, DB-level unique constraint on
(user_client_assignment_id, employee_id) is possible here (unlike
UserClientAssignment/ManagerEmployeeAssignment, which need one ACTIVE row
among possibly many REVOKED ones) because this table always has at most
ONE row per pair - hide/restore toggles that single row's status rather
than ever creating a second row for the same pair. This gives a real
database-level duplicate guard (both SQLite and Azure SQL support a plain
unique index identically), with the repository layer re-checking first for
a friendly "already hidden" / "already restored" response instead of
surfacing a raw IntegrityError race.

Effective-scope arithmetic (see app/services/scope.py, TEAM_SCOPED branch):

    effective_team = (bamboo_derived UNION portal_added) MINUS hidden

Where `hidden` is exactly the set of employee_ids with an ACTIVE
TeamMemberExclusion row for that manager's user_client_assignment_id.
Portal-hidden always wins: it is subtracted last, after the union, so it
suppresses visibility regardless of which source(s) supplied it.

Strictly additive: no existing column, table or row is touched. A fresh
TeamMemberExclusion table starts empty, so no existing user's effective
team changes the moment this migration lands (Required behaviour §1).
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

EXCLUSION_STATUS_ACTIVE = "ACTIVE"
EXCLUSION_STATUS_RESTORED = "RESTORED"
EXCLUSION_STATUSES = (EXCLUSION_STATUS_ACTIVE, EXCLUSION_STATUS_RESTORED)


class TeamMemberExclusion(UUIDPKMixin, TimestampMixin, Base):
    """
    A portal-only "hide this BambooHR-derived (or portal-added) employee
    from this one Team-scoped Client Manager" override. See module
    docstring for the full effective-scope rule.
    """

    __tablename__ = "team_member_exclusions"
    __table_args__ = (
        UniqueConstraint(
            "user_client_assignment_id", "employee_id", name="uq_team_member_exclusion_assignment_employee"
        ),
    )

    user_client_assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_client_assignments.id"), index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=EXCLUSION_STATUS_ACTIVE, nullable=False)
    # Optional admin-facing note - never required, never surfaced outside
    # the admin audit/management UI.
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    restored_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
