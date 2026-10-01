import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

STATUS_PENDING = "PENDING"
STATUS_APPROVED = "APPROVED"
STATUS_CONVERTED = "CONVERTED"
STATUS_REJECTED = "REJECTED"

# Pre-assignment application mode. Only ADD is honoured this release
# (additive access, i.e. today's behaviour). REPLACE / RESTRICT are
# reserved for a future change and MUST NOT be acted on until then - the
# admin API rejects anything other than ADD.
MODE_ADD = "ADD"
MODE_REPLACE = "REPLACE"
MODE_RESTRICT = "RESTRICT"
SUPPORTED_MODES = (MODE_ADD,)

# Provenance of the pre-assignment row itself.
SOURCE_ADMIN = "ADMIN"
SOURCE_DEV_SEED = "DEV_SEED"

# Manager access scope, only meaningful when intended_role == CLIENT_MANAGER
# (app/models/assignment.py's CLIENT_WIDE/TEAM_SCOPED values, mirrored here
# rather than imported to avoid a models->models cross-import cycle - see
# app/models/assignment.py for the canonical definitions these must match).
# A null value on a CLIENT_MANAGER row means "predates this column" and is
# interpreted as CLIENT_WIDE at read/conversion time (see
# app/services/provisioning.py::_resolve_manager_scope) - existing pending
# Client Manager pre-assignments were created under the historical
# assumption that they become Client-wide, and the migration that added
# this column deliberately does NOT rewrite those rows; the compatibility
# interpretation lives in code instead, so it is one documented rule rather
# than a one-off data mutation. Never silently reinterpreted as TEAM_SCOPED.
MANAGER_SCOPE_CLIENT_WIDE = "CLIENT_WIDE"
MANAGER_SCOPE_TEAM_SCOPED = "TEAM_SCOPED"
MANAGER_SCOPES = (MANAGER_SCOPE_CLIENT_WIDE, MANAGER_SCOPE_TEAM_SCOPED)

# PortalPreassignmentEmployeeAssignment lifecycle (mirrors
# ManagerEmployeeAssignment's ACTIVE/REVOKED convention).
TEAM_MEMBER_STATUS_ACTIVE = "ACTIVE"
TEAM_MEMBER_STATUS_REVOKED = "REVOKED"


class PortalPreassignment(UUIDPKMixin, TimestampMixin, Base):
    """Approved access intent before first Entra login (FLOW.md §6/§8)."""

    __tablename__ = "portal_preassignments"

    email: Mapped[str] = mapped_column(String(320), index=True)
    email_normalized: Mapped[str] = mapped_column(String(320), index=True)
    intended_role: Mapped[str] = mapped_column(String(32))  # CLIENT_USER | CLIENT_MANAGER | DIJI_CS | PORTAL_ADMIN
    client_id_hint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=STATUS_PENDING)
    mode: Mapped[str] = mapped_column(String(16), default=MODE_ADD, nullable=False)
    # Deliberate administrator choice, only set for intended_role ==
    # CLIENT_MANAGER (enforced in the repository/API layer, never inferred).
    # Null for every other role, and null is a valid, meaningful state for a
    # legacy CLIENT_MANAGER row too (see MANAGER_SCOPE_* comment above) -
    # this column is never defaulted to a value on create; an admin must
    # choose explicitly for a brand-new Client Manager pre-assignment.
    manager_scope: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Conversion provenance - set exactly once when the intent is
    # activated on login (app/services/provisioning.py). A CONVERTED row is
    # never silently reset to PENDING by an ordinary "create" - an admin
    # must explicitly reopen it (PATCH status=PENDING).
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    converted_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default=SOURCE_ADMIN, nullable=False)


class PortalPreassignmentEmployeeAssignment(UUIDPKMixin, TimestampMixin, Base):
    """
    A pending Team-scoped Client Manager pre-assignment's selected team
    member, chosen by an admin before the manager's first sign-in. Kept as
    an explicit, normalized pending model (NOT a reuse of
    ManagerEmployeeAssignment, which requires a real UserClientAssignment -
    see app/models/assignment.py) so a pending selection has nowhere to be
    misread as an already-provisioned relationship.

    On successful first-login conversion (app/services/provisioning.py),
    each ACTIVE row here is translated 1:1 into a real
    ManagerEmployeeAssignment under the newly created UserClientAssignment;
    this table itself is never read by app/services/scope.py and never
    grants visibility on its own.
    """

    __tablename__ = "portal_preassignment_employee_assignments"

    portal_preassignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portal_preassignments.id"), index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=TEAM_MEMBER_STATUS_ACTIVE, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
