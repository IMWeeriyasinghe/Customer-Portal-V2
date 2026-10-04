"""
Pre-login ("prospective") team-visibility exclusions (v2.10.0).

TeamMemberExclusion (app/models/team_member_override.py) requires a real
UserClientAssignment, which can only exist after a person has actually
logged in once. A TEAM_SCOPED CLIENT_MANAGER PortalPreassignment has no
such row yet, so there was previously no way to hide an unwanted
BambooHR-derived employee from a never-logged-in manager's prospective
preview (see Part 1a of the validated plan - the "Asha" scenario).

PortalPreassignmentTeamExclusion is the pre-login mirror of
TeamMemberExclusion, keyed to a PortalPreassignment instead of a
UserClientAssignment - same two-table precedent already established by
PortalPreassignmentEmployeeAssignment (pre-login) /
ManagerEmployeeAssignment (post-login). It reuses the same
ACTIVE/RESTORED status vocabulary (EXCLUSION_STATUS_* from
team_member_override.py) rather than inventing a third lifecycle.

Lifecycle (see app/services/provisioning.py and the validated plan's
preassignment-lifecycle matrix):
- Hide sets status=ACTIVE. Restore sets status=RESTORED. Never deleted -
  history is kept for audit, exactly like TeamMemberExclusion.
- `restored_by_user_id IS NULL` on a RESTORED row distinguishes a
  system-triggered invalidation (client/role/scope change invalidating
  the whole set, or a stale carry-forward skip) from a deliberate admin
  Restore click - the same two-signal convention `created_by_user_id`
  already carries (NULL = system-created, e.g. none currently, reserved
  for symmetry).
- Never cascade-deleted when the parent preassignment changes - the same
  house convention PortalPreassignmentEmployeeAssignment / ManagerEmployeeAssignment
  already follow: flip a status field on the row that changed, never
  hard-delete a child row.
- At real first-login conversion, each surviving ACTIVE row is
  revalidated against current BambooHR-derived membership and, if still
  valid, carried forward into a real TeamMemberExclusion row (see
  app/services/provisioning.py::_activate_preassignment). A stale row is
  skipped (audited), never carried forward, never blocks conversion.

No portal action backed by this table ever writes to BambooHR - purely a
portal-local visibility suppression, exactly like TeamMemberExclusion.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin
from app.models.team_member_override import (  # noqa: F401 - re-exported for callers
    EXCLUSION_STATUS_ACTIVE,
    EXCLUSION_STATUS_RESTORED,
    EXCLUSION_STATUSES,
)


class PortalPreassignmentTeamExclusion(UUIDPKMixin, TimestampMixin, Base):
    """
    A portal-only "hide this BambooHR-derived employee from this one
    pending TEAM_SCOPED CLIENT_MANAGER preassignment's prospective
    preview" override. Pre-login mirror of TeamMemberExclusion - see
    module docstring.
    """

    __tablename__ = "portal_preassignment_team_exclusions"
    __table_args__ = (
        UniqueConstraint(
            "portal_preassignment_id",
            "employee_id",
            name="uq_preassignment_team_exclusion_preassignment_employee",
        ),
    )

    portal_preassignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portal_preassignments.id"), index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=EXCLUSION_STATUS_ACTIVE, nullable=False)
    # Optional admin-facing note - never required, never surfaced outside
    # the admin audit/management UI.
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    restored_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
