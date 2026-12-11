"""
RBAC core: roles, permissions, their edges, and user↔role grants.

This is the granular-authorization layer that replaces the single
``users.is_portal_admin`` boolean (see
docs/plans — "Granular Roles, Data Scope & Delegated Administration").

Two planes, kept separate:

* **Function roles** (this module) grant *capabilities* (permission keys).
* **Data scope** — what rows a user can see — stays relationship-derived
  (``user_client_assignments`` / ``manager_employee_assignments`` /
  ``derived_access_grants`` via ``app/services/scope.py``). The only scope a
  function role contributes is the derived ``ALL_CLIENTS`` / ``UNRESTRICTED``
  breadth implied by ``org_wide_viewer`` / ``portal_administrator`` — computed,
  never stored.

The catalogue constants below (``PERMISSION_CATALOGUE``, ``ROLE_CATALOGUE``,
``ROLE_PERMISSIONS``) are the single source of truth. The Alembic migration
``a0b1c2d3e4f5_add_rbac_core`` seeds real databases from them; ``seed_rbac_catalogue``
(``app/repositories/rbac.py``) mirrors them into ``create_all``-built schemas
(tests, dev seed). A later catalogue change ships as its own migration.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin, utcnow

# --------------------------------------------------------------------------- #
# Role keys                                                                   #
# --------------------------------------------------------------------------- #
# The four *assignable* function roles.
ROLE_ORG_WIDE_VIEWER = "org_wide_viewer"
ROLE_PORTAL_CONTENT_EDITOR = "portal_content_editor"
ROLE_PORTAL_OPERATIONS_MANAGER = "portal_operations_manager"
ROLE_PORTAL_ADMINISTRATOR = "portal_administrator"
# v2.28.0 (CP-02/CP-03): every Portal Administrator capability PLUS the
# super-admin-only permissions below (Back of House visibility, global Team
# Member Leave Approval). Held by the protected system owner; never granted
# implicitly by the is_portal_admin shim.
ROLE_PORTAL_SUPER_ADMINISTRATOR = "portal_super_administrator"

FIXED_GRANTABLE_ROLES: tuple[str, ...] = (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_CONTENT_EDITOR,
    ROLE_PORTAL_OPERATIONS_MANAGER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
)

# The implicit baseline persona. Resolved in code (compute_permissions) - it is
# never seeded in ``roles`` and never gets a ``user_roles`` row.
BASELINE_PERSONA_KEY = "portal_user"
BASELINE_PERSONA_DISPLAY_NAME = "Portal User"

# --------------------------------------------------------------------------- #
# Permission keys (resource.action)                                           #
# --------------------------------------------------------------------------- #
PERM_DASHBOARD_VIEW = "dashboard.view"
PERM_STAFF_VIEW = "staff.view"
PERM_LEAVE_VIEW = "leave.view"
PERM_CALENDAR_VIEW = "calendar.view"
PERM_DASHBOARD_CONTENT_VIEW = "dashboard_content.view"
PERM_DASHBOARD_CONTENT_MANAGE = "dashboard_content.manage"
PERM_SYNC_VIEW = "sync.view"
PERM_SYNC_RUN = "sync.run"
PERM_OPERATIONAL_AUDIT_VIEW = "operational_audit.view"
PERM_SECURITY_AUDIT_VIEW = "security_audit.view"
PERM_IMPERSONATION_USE = "impersonation.use"
PERM_ACCESS_MANAGE = "access.manage"
PERM_TEAM_ASSIGNMENTS_MANAGE = "team_assignments.manage"
# Granular successors to access.manage (v2.5.0) - access.manage itself is kept
# as a still-valid alternative on every endpoint below during the transition
# (see require_any_permission call sites in api/v1/admin.py); it is not
# granted by any ROLE_PERMISSIONS row today (only portal_administrator, via
# ALL_PERMISSIONS), so splitting it needed no role-mapping migration.
PERM_ACCESS_USERS_VIEW = "access_users.view"
PERM_ACCESS_USERS_MANAGE = "access_users.manage"
PERM_ACCESS_RELATIONSHIPS_VIEW = "access_relationships.view"
PERM_ACCESS_RELATIONSHIPS_MANAGE = "access_relationships.manage"
PERM_ACCESS_EFFECTIVE_VIEW = "access_effective.view"
# Deliberately NOT independently grantable (see NON_GRANTABLE_PERMISSIONS
# below) - _require_actor_is_portal_administrator() in api/v1/admin.py hard-
# requires the portal_administrator ROLE for every Effective Access mutation
# regardless of which permission gates the route, so granting this key to
# anyone else would be a checkbox that can never do anything.
PERM_ACCESS_EFFECTIVE_MANAGE = "access_effective.manage"
PERM_PREASSIGNMENTS_VIEW = "preassignments.view"
PERM_PREASSIGNMENTS_MANAGE = "preassignments.manage"
# Granular Team Visibility successors (v2.10.0) - team_assignments.manage
# itself is kept as a still-valid alternative on every endpoint below during
# the transition (require_any_permission call sites in api/v1/admin.py);
# it is not granted by any ROLE_PERMISSIONS row today (only
# portal_administrator, via ALL_PERMISSIONS), so splitting it needed no
# role-mapping migration - same shape as the access.manage split (v2.5.0).
PERM_ACCESS_LOOKUP_VIEW = "access_lookup.view"
PERM_TEAM_ASSIGNMENTS_VIEW = "team_assignments.view"
PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS = "team_assignments.manage_assignments"
PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS = "team_assignments.manage_exclusions"
PERM_DERIVED_ACCESS_VIEW = "derived_access.view"
PERM_DERIVED_ACCESS_MANAGE = "derived_access.manage"
PERM_DATA_EXPLORER_VIEW = "data_explorer.view"
PERM_PORTAL_INVITATIONS_MANAGE = "portal_invitations.manage"
PERM_PORTAL_INVITATIONS_TEST_DELIVERY = "portal_invitations.test_delivery"
# Client Services (v2.16.0). client_documents.view is a BASELINE capability:
# it opens nothing by itself - which clients' documents a user may read is
# decided per request from their own ACTIVE client relationships
# (app/services/client_services.py), never from this key alone.
PERM_CLIENT_DOCUMENTS_VIEW = "client_documents.view"
PERM_CLIENT_DOCUMENTS_MANAGE = "client_documents.manage"
# Merchandise requests (v2.17.0). .submit is BASELINE, like .view above: who
# may actually submit for which client is decided per request from the REAL
# signed-in user's ACTIVE Client User / Client Manager relationships
# (app/services/client_services.py) - never from this key alone.
PERM_MERCHANDISE_REQUESTS_SUBMIT = "merchandise_requests.submit"
PERM_MERCHANDISE_REQUESTS_VIEW = "merchandise_requests.view"
PERM_MERCHANDISE_REQUESTS_MANAGE = "merchandise_requests.manage"
# Merchandise catalogue (v2.20.0) - Management only. .view lists products
# and previews drafts exactly as customers would see them; .manage creates,
# edits, uploads images, configures variants, publishes/unpublishes and
# archives. Neither confers any customer relationship or submission right.
PERM_MERCHANDISE_CATALOGUE_VIEW = "merchandise_catalogue.view"
PERM_MERCHANDISE_CATALOGUE_MANAGE = "merchandise_catalogue.manage"
# v2.28.0. Back of House (BambooHR Department "Dijital Team") employee
# visibility - Portal Super Administrator only (see
# app/services/employee_eligibility.py, the single home of the rule).
PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW = "employees.back_of_house.view"
# v2.28.0 Team Member Leave Approval. leave.approve is the functional
# capability; it is DERIVED (compute_permissions) for a user holding an
# active external Client User / Client Manager relationship, never part of
# the baseline, and is not granted to ordinary Portal Administrators.
# leave.approve_all is the Super Administrator's global (any client) scope.
PERM_LEAVE_APPROVE = "leave.approve"
PERM_LEAVE_APPROVE_ALL = "leave.approve_all"

# Held implicitly by every *active authenticated* user (the baseline persona).
# Breadth is still governed by data scope - a read capability is not data
# breadth. A user with no relationships / no ALL_CLIENTS role still sees an
# empty /staff and /leave.
BASELINE_PERMISSIONS: tuple[str, ...] = (
    PERM_DASHBOARD_VIEW,
    PERM_STAFF_VIEW,
    PERM_LEAVE_VIEW,
    PERM_CALENDAR_VIEW,
    PERM_CLIENT_DOCUMENTS_VIEW,
    PERM_MERCHANDISE_REQUESTS_SUBMIT,
)

# key -> human description (used by the migration seed and seed_rbac_catalogue).
PERMISSION_CATALOGUE: dict[str, str] = {
    PERM_DASHBOARD_VIEW: "View the Dashboard.",
    PERM_STAFF_VIEW: "View the Assigned Team directory (rows limited by data scope).",
    PERM_LEAVE_VIEW: "View Leave balances and requests (rows limited by data scope).",
    PERM_CALENDAR_VIEW: "View the Calendar.",
    PERM_DASHBOARD_CONTENT_VIEW: "View the Dashboard Content admin list.",
    PERM_DASHBOARD_CONTENT_MANAGE: "Create, update and delete Dashboard announcements, media and attachments.",
    PERM_SYNC_VIEW: "View BambooHR synchronization run history and status.",
    PERM_SYNC_RUN: "Trigger a BambooHR synchronization run.",
    PERM_OPERATIONAL_AUDIT_VIEW: (
        "View the operational slice of the audit log "
        "(sync execution, scheduler health, verification and reconcile results)."
    ),
    PERM_SECURITY_AUDIT_VIEW: (
        "View the full audit log, including identity, access, impersonation and configuration events."
    ),
    PERM_IMPERSONATION_USE: "Start and stop View-As sessions (targets limited to the operator's data scope).",
    PERM_ACCESS_MANAGE: "Manage portal users, client relationships and pre-assignments.",
    PERM_ACCESS_USERS_VIEW: "View the portal users list and detail.",
    PERM_ACCESS_USERS_MANAGE: "Deactivate/reactivate portal users and promote/demote Portal Administrator status.",
    PERM_ACCESS_RELATIONSHIPS_VIEW: (
        "View client relationships (Client User / Client Manager / Diji CS assignments)."
    ),
    PERM_ACCESS_RELATIONSHIPS_MANAGE: "Grant and revoke client relationships.",
    PERM_ACCESS_EFFECTIVE_VIEW: "View a user's effective permissions (role-derived and directly granted).",
    PERM_ACCESS_EFFECTIVE_MANAGE: (
        "Grant or revoke one individual capability grant. Portal-Administrator-only in practice: "
        "the mutation endpoints also hard-require the portal_administrator role, so this key is "
        "never independently grantable to anyone else."
    ),
    PERM_PREASSIGNMENTS_VIEW: "View Portal Preassignments (approved access intent before first Entra login).",
    PERM_PREASSIGNMENTS_MANAGE: "Create, update and revoke Portal Preassignments.",
    PERM_TEAM_ASSIGNMENTS_MANAGE: "Manage team-scoped manager/employee assignments.",
    PERM_ACCESS_LOOKUP_VIEW: (
        "View Access Lookup's consolidated, read-only pre-login identity search and detail."
    ),
    PERM_TEAM_ASSIGNMENTS_VIEW: (
        "View team-scoped manager/employee assignments, effective team composition, "
        "and prospective (pre-login) team previews."
    ),
    PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS: (
        "Add or remove a portal-curated team member, provisioned or pending pre-login."
    ),
    PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS: (
        "Hide or restore a BambooHR-derived team member, provisioned or pending pre-login."
    ),
    PERM_DERIVED_ACCESS_VIEW: "View derived-access grants, status, orphans and dry-run results.",
    PERM_DERIVED_ACCESS_MANAGE: "Manage derived-access suppressions, per-user reconcile and phase transitions.",
    PERM_DATA_EXPLORER_VIEW: "Browse the platform's underlying tables in the read-only Data Explorer.",
    PERM_PORTAL_INVITATIONS_MANAGE: (
        "Invite people to the portal and track rollout: select recipients, send single or controlled "
        "bulk invitations, preview the branded message, and see sent / failed / logged-in status."
    ),
    PERM_CLIENT_DOCUMENTS_VIEW: (
        "View and download Client Services brochures and documents for clients the user has an "
        "active Client User, Client Manager or Diji CS relationship with."
    ),
    PERM_CLIENT_DOCUMENTS_MANAGE: (
        "Upload, rename, replace and remove client brochures and documents (Management → Client Documents)."
    ),
    PERM_MERCHANDISE_REQUESTS_SUBMIT: (
        "Request standard merchandise for a client the user has an active Client User or Client Manager "
        "relationship with (creates a HubSpot ticket for Dijital Team)."
    ),
    PERM_MERCHANDISE_REQUESTS_VIEW: (
        "View the merchandise request log and reconcile requests whose HubSpot ticket could not be confirmed."
    ),
    PERM_MERCHANDISE_REQUESTS_MANAGE: (
        "Configure merchandise request settings: HubSpot default owner and notification recipients."
    ),
    PERM_MERCHANDISE_CATALOGUE_VIEW: (
        "View the Branded Merchandise catalogue in Management, including drafts, and preview products "
        "as customers will see them."
    ),
    PERM_MERCHANDISE_CATALOGUE_MANAGE: (
        "Create and edit Branded Merchandise products: photographs, size guides, sizes, colours, variants, "
        "measurements, availability, publication and archiving (Management → Merchandise Catalogue)."
    ),
    PERM_PORTAL_INVITATIONS_TEST_DELIVERY: (
        "Send a fixed, non-invitation diagnostic email to any address to verify the mail channel is "
        "working, without creating portal access, an Entra guest, or a portal invitation."
    ),
    PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW: (
        "View Back of House team members (BambooHR Department \"Dijital Team\"). "
        "Portal Super Administrator only."
    ),
    PERM_LEAVE_APPROVE: (
        "Approve or reject Front of House team member leave requests within the user's own "
        "client/team scope (Team Member Leave Approval)."
    ),
    PERM_LEAVE_APPROVE_ALL: (
        "Approve or reject leave for every eligible Front of House team member across all clients. "
        "Portal Super Administrator only."
    ),
}

ALL_PERMISSIONS: tuple[str, ...] = tuple(PERMISSION_CATALOGUE.keys())

# Permissions an ordinary Portal Administrator (role or is_portal_admin shim)
# does NOT hold - only the Portal Super Administrator role grants them.
SUPER_ADMIN_ONLY_PERMISSIONS: tuple[str, ...] = (
    PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW,
    PERM_LEAVE_APPROVE,
    PERM_LEAVE_APPROVE_ALL,
)
ADMINISTRATOR_PERMISSIONS: tuple[str, ...] = tuple(
    k for k in ALL_PERMISSIONS if k not in SUPER_ADMIN_ONLY_PERMISSIONS
)

# Every permission that, if held, makes the Management area relevant to the
# caller (mirrors apps/web/lib/api.ts MANAGEMENT_PERMISSIONS). The four
# baseline *.view permissions are deliberately excluded - every active user
# holds them. Used to gate GET /admin/overview-summary and (frontend) the
# "Management" nav entry.
# v2.28.0: leave.approve is a customer-facing (relationship-derived)
# capability, not a Management one - holding it must never surface the
# Management area.
MANAGEMENT_PERMISSIONS: tuple[str, ...] = tuple(
    k for k in ALL_PERMISSIONS if k not in BASELINE_PERMISSIONS and k != PERM_LEAVE_APPROVE
)

# Permission keys that may be granted to an individual user through the
# per-user additive entitlement layer (``user_permission_grants`` /
# app/services/permissions.py::compute_permissions). Deliberately EXACTLY the
# non-baseline Management capabilities: the four baseline ``*.view`` keys are
# held implicitly by every active user, so a "direct grant" of one would be a
# no-op and is rejected with a 400 at the API boundary. Roles stay the source
# of *default* capability; this layer only ever ADDS a capability to one user
# (grant-only - there is no per-user deny in this phase).
# Excluded from direct-grant eligibility even though non-baseline: granting
# access_effective.manage to anyone who isn't already a Portal Administrator
# would be inert (the mutation endpoints separately hard-require the
# portal_administrator ROLE, see _require_actor_is_portal_administrator in
# api/v1/admin.py) - offering it as a grantable checkbox would be misleading.
#
# v2.10.0: access.manage and team_assignments.manage join this set too -
# retired from NEW direct grants only (see app/models/rbac.py module-level
# docs and the migration q3a4b5c6d7e8 docstring for the full transition
# policy). This is purely additive/forward-looking:
# - existing direct holders are additively backfilled with the narrower
#   keys they already, functionally, held (q3a4b5c6d7e8) - never revoked.
# - revoke_user_permission has no non-grantable check at all (see that
#   function below) - an existing holder can always be revoked.
# - endpoint gates keep accepting both legacy keys indefinitely via the
#   existing require_any_permission(legacy, new_key, ...) OR-pattern - no
#   forced sunset date, consistent with access_effective.manage's own
#   precedent and access.manage's own still-undated v2.5.0 transition.
# - role-derived access (portal_administrator -> ALL_PERMISSIONS) is
#   entirely unaffected - NON_GRANTABLE_PERMISSIONS is never consulted by
#   compute_permissions.
NON_GRANTABLE_PERMISSIONS: frozenset[str] = frozenset(
    {PERM_ACCESS_EFFECTIVE_MANAGE, PERM_ACCESS_MANAGE, PERM_TEAM_ASSIGNMENTS_MANAGE}
    # v2.28.0: super-admin-only and relationship-derived keys are never
    # directly grantable to an individual user.
    | set(SUPER_ADMIN_ONLY_PERMISSIONS)
)

# Legacy broad keys retired from new direct grants (v2.10.0) -> the specific
# replacement key(s) to name in grant_user_permission's 400 message. Keeps
# that message informative (rather than access_effective.manage's "Portal-
# Administrator-only" rationale, which is wrong for a legacy-retirement
# reason) without hardcoding per-key text at the call site.
LEGACY_NON_GRANTABLE_REPLACEMENTS: dict[str, tuple[str, ...]] = {
    PERM_TEAM_ASSIGNMENTS_MANAGE: (
        PERM_TEAM_ASSIGNMENTS_VIEW,
        PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS,
        PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS,
    ),
    PERM_ACCESS_MANAGE: (
        PERM_ACCESS_USERS_VIEW,
        PERM_ACCESS_USERS_MANAGE,
        PERM_ACCESS_RELATIONSHIPS_VIEW,
        PERM_ACCESS_RELATIONSHIPS_MANAGE,
        PERM_ACCESS_EFFECTIVE_VIEW,
        PERM_PREASSIGNMENTS_VIEW,
        PERM_PREASSIGNMENTS_MANAGE,
        PERM_ACCESS_LOOKUP_VIEW,
    ),
}

GRANTABLE_DIRECT_PERMISSIONS: tuple[str, ...] = tuple(
    k for k in MANAGEMENT_PERMISSIONS if k not in NON_GRANTABLE_PERMISSIONS
)

# --------------------------------------------------------------------------- #
# Role catalogue                                                              #
# --------------------------------------------------------------------------- #
ROLE_CATALOGUE: dict[str, dict[str, str]] = {
    ROLE_ORG_WIDE_VIEWER: {
        "display_name": "Organisation-wide Viewer",
        "description": (
            "Manager-equivalent read of Dashboard, Assigned Team, Leave and Calendar across all "
            "external clients and teams, including date of birth for employees within scope "
            "(same as a Client Manager). No Management capability. Excludes internal-bench and "
            "needs-review clients."
        ),
    },
    ROLE_PORTAL_CONTENT_EDITOR: {
        "display_name": "Portal Content Editor",
        "description": (
            "Manage the Dashboard hero carousel and news content. "
            "No workforce data breadth unless separately assigned."
        ),
    },
    ROLE_PORTAL_OPERATIONS_MANAGER: {
        "display_name": "Portal Operations Manager",
        "description": (
            "Monitor and trigger BambooHR synchronization, view derived-access state, and read the "
            "operational audit log. No security audit, no derived-access configuration."
        ),
    },
    ROLE_PORTAL_SUPER_ADMINISTRATOR: {
        "display_name": "Portal Super Administrator",
        "description": (
            "Every Portal Administrator capability plus Back of House team member visibility and "
            "global Team Member Leave Approval for all Front of House team members. Reserved for "
            "the protected system owner."
        ),
    },
    ROLE_PORTAL_ADMINISTRATOR: {
        "display_name": "Portal Administrator",
        "description": (
            "Full portal administration. Holds every permission and unrestricted data scope. "
            "Replaces the legacy is_portal_admin flag."
        ),
    },
}

# role key -> the permissions it grants *in addition to* the implicit baseline.
# portal_administrator holds every permission (baseline included).
ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    ROLE_ORG_WIDE_VIEWER: (),
    ROLE_PORTAL_CONTENT_EDITOR: (
        PERM_DASHBOARD_CONTENT_VIEW,
        PERM_DASHBOARD_CONTENT_MANAGE,
    ),
    ROLE_PORTAL_OPERATIONS_MANAGER: (
        PERM_SYNC_VIEW,
        PERM_SYNC_RUN,
        PERM_OPERATIONAL_AUDIT_VIEW,
        PERM_DERIVED_ACCESS_VIEW,
    ),
    ROLE_PORTAL_ADMINISTRATOR: ADMINISTRATOR_PERMISSIONS,
    ROLE_PORTAL_SUPER_ADMINISTRATOR: ALL_PERMISSIONS,
}

# Roles whose active membership implies data-scope breadth. Computed in
# ``compute_scope`` - there is no stored ALL_CLIENTS assignment in v1.
ROLES_IMPLYING_ALL_CLIENTS: tuple[str, ...] = (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
)
ROLES_IMPLYING_UNRESTRICTED: tuple[str, ...] = (ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR)

# Roles whose holders see manager-restricted HR detail (e.g. date of birth).
# org_wide_viewer is included (2026-09 correction, user-directed): it gets the
# full manager-equivalent view, date_of_birth included, for employees within
# its authorised scope - identical to a Client Manager. (Informational; the
# actual gate is Scope.hr_detail_visible, left at its default True for this
# role in compute_scope.)
ROLES_WITH_HR_DETAIL: tuple[str, ...] = (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
)


def permissions_for_role_keys(role_keys: set[str] | frozenset[str]) -> set[str]:
    """Union of granted permissions for a set of role keys (baseline excluded)."""
    out: set[str] = set()
    for key in role_keys:
        out.update(ROLE_PERMISSIONS.get(key, ()))
    return out


# --------------------------------------------------------------------------- #
# ORM models                                                                  #
# --------------------------------------------------------------------------- #
class Role(UUIDPKMixin, TimestampMixin, Base):
    """A fixed, system-defined function role. Not user-creatable in v1."""

    __tablename__ = "roles"

    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128), default="")
    description: Mapped[str] = mapped_column(String(512), default="")
    is_system: Mapped[bool] = mapped_column(default=True, nullable=False)


class Permission(UUIDPKMixin, TimestampMixin, Base):
    """A single capability, keyed ``resource.action``."""

    __tablename__ = "permissions"

    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    description: Mapped[str] = mapped_column(String(512), default="")


class RolePermission(TimestampMixin, Base):
    """Edge: a role grants a permission. Composite PK, dialect-portable."""

    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )


class UserRole(UUIDPKMixin, TimestampMixin, Base):
    """
    A grant of a function role to a user. Soft-revoke semantics, matching the
    other relationship tables (``user_client_assignments`` etc.): active ==
    ``revoked_at IS NULL``.

    Exactly ONE row exists per ``(user_id, role_id)`` pair - enforced by a
    plain (non-partial) database UNIQUE constraint, portable identically
    across SQLite and Azure SQL (unlike a WHERE-filtered/partial unique index,
    which the two dialects express differently - that concern is why
    ``UserClientAssignment`` deliberately does NOT have a DB constraint and
    instead allows one closed row per revoke. This table takes the opposite,
    stricter design: an authorization-grant table must reject a duplicate
    grant at the database itself, not only in application code that can race
    or be bypassed by a future code path or manual maintenance).

    Because of that constraint, the lifecycle is UPSERT, never
    insert-a-new-row-per-event:

    * **first grant** - insert the one row for this ``(user_id, role_id)``.
    * **revoke** - ``UPDATE`` that same row: set ``revoked_at`` +
      ``revoked_by_user_id``. Never insert a second row for the pair - the
      UNIQUE constraint would reject it.
    * **re-grant after a revoke** - ``UPDATE`` (reactivate) that same row:
      clear ``revoked_at`` / ``revoked_by_user_id``, refresh ``granted_at`` /
      ``granted_by_user_id``. Still never an ``INSERT``.
    * **concurrent duplicate grant** - two racing ``INSERT``s for the same
      pair: the database's UNIQUE constraint lets exactly one succeed, and the
      other raises an integrity error; the loser must catch it and fall back
      to the reactivate-by-``UPDATE`` path above.

    The full grant/revoke *history* is not reconstructable from this table's
    row history (there is only ever one row) - it lives entirely in the audit
    log (``role.granted`` / ``role.revoked`` events), which is unaffected by
    this table's upsert lifecycle.
    """

    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role_id", name="uq_user_roles_user_id_role_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("roles.id"), index=True)
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class UserPermissionGrant(UUIDPKMixin, TimestampMixin, Base):
    """
    A single *additive* per-user capability grant - the granular successor to
    "give this one Organisation-wide Viewer Impersonation too, without inventing
    a fifth role". Roles remain the source of default capability
    (``ROLE_PERMISSIONS``, code-defined); a row here only ever ADDS a permission
    key to one user's effective set (grant-only - no per-user deny in this
    phase). ``permission_key`` must be in ``GRANTABLE_DIRECT_PERMISSIONS``,
    validated at the API boundary against the code catalogue - there is no FK to
    ``permissions`` so the catalogue stays the single source of truth (mirrors
    how ``user_roles`` validates ``role_key`` against ``FIXED_GRANTABLE_ROLES``).

    Same soft-revoke UPSERT lifecycle as ``UserRole`` (see that class's
    docstring): a plain DB ``UNIQUE(user_id, permission_key)`` constraint means
    exactly one row per pair for the table's lifetime; grant / revoke / re-grant
    are all UPDATEs of that one row, never a fresh INSERT per event. Active ==
    ``revoked_at IS NULL``. The full grant/revoke history lives in the audit log
    (``permission.granted`` / ``permission.revoked``), not this table.

    ``reason`` is required non-empty at grant time (governance: every direct
    escalation must carry a why).
    """

    __tablename__ = "user_permission_grants"
    __table_args__ = (
        UniqueConstraint("user_id", "permission_key", name="uq_user_permission_grants_user_id_permission_key"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    permission_key: Mapped[str] = mapped_column(String(64), index=True)
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str] = mapped_column(String(512), default="", nullable=False)
