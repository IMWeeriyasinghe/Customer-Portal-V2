"""add rbac core (roles, permissions, role_permissions, user_roles)

Introduces the granular-authorization schema that will replace the single
``users.is_portal_admin`` boolean (see the "Granular Roles, Data Scope &
Delegated Administration" architecture plan). Four tables:

  - roles              the four assignable function roles (fixed, seeded)
  - permissions         the sixteen resource.action capabilities (fixed, seeded)
  - role_permissions    which permissions each role grants (seeded)
  - user_roles          who currently holds which role - created EMPTY here;
                         populated by a later data-migration that backfills
                         every existing is_portal_admin=True user onto
                         portal_administrator

Purely additive; ``is_portal_admin`` remains the sole enforced gate until every
route is converted in a later migration/PR. This migration on its own changes
no observable behaviour.

The catalogue seeded below is a snapshot of app/models/rbac.py at the time this
migration was written. A later catalogue change (new permission, renamed role,
...) ships as its own migration rather than editing this one.

Note on data-scope: ``org_wide_viewer`` / ``portal_administrator`` imply
ALL_CLIENTS / UNRESTRICTED read scope, but that scope is *computed* from
active role membership at request time (app/services/scope.py) - there is no
scope-assignment table here, deliberately (see architecture plan §5).

``user_roles`` carries a plain (non-partial) UNIQUE constraint on
``(user_id, role_id)`` - portable identically across SQLite and Azure SQL,
unlike a WHERE-filtered/partial unique index (which is why
``user_client_assignments`` deliberately does NOT have a DB-level constraint
and instead allows one closed row per revoke - an authorization-grant table
takes the stricter approach here: a duplicate grant must be rejected by the
database itself, not only by application code, which can race under
concurrent requests or be bypassed by a future code path or manual
maintenance). Consequently there is exactly one row per (user, role) pair for
the table's lifetime; grant/revoke/re-grant are all UPDATEs of that one row
(see app/models/rbac.py::UserRole for the full lifecycle), never a fresh
INSERT per event. The complete grant/revoke history lives in the audit log,
not in this table's row history.

Revision ID: a0b1c2d3e4f5
Revises: c4d6e8a0b2f3
Create Date: 2026-09-04 09:00:00.000000

"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a0b1c2d3e4f5"
down_revision: Union[str, Sequence[str], None] = "c4d6e8a0b2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# --------------------------------------------------------------------------- #
# Catalogue snapshot (mirrors app/models/rbac.py at write time)               #
# --------------------------------------------------------------------------- #
_PERMISSIONS: dict[str, str] = {
    "dashboard.view": "View the Dashboard.",
    "staff.view": "View the Assigned Team directory (rows limited by data scope).",
    "leave.view": "View Leave balances and requests (rows limited by data scope).",
    "calendar.view": "View the Calendar.",
    "dashboard_content.view": "View the Dashboard Content admin list.",
    "dashboard_content.manage": "Create, update and delete Dashboard announcements, media and attachments.",
    "sync.view": "View BambooHR synchronization run history and status.",
    "sync.run": "Trigger a BambooHR synchronization run.",
    "operational_audit.view": (
        "View the operational slice of the audit log "
        "(sync execution, scheduler health, verification and reconcile results)."
    ),
    "security_audit.view": (
        "View the full audit log, including identity, access, impersonation and configuration events."
    ),
    "impersonation.use": "Start and stop View-As sessions (targets limited to the operator's data scope).",
    "access.manage": "Manage portal users, client relationships and pre-assignments.",
    "team_assignments.manage": "Manage team-scoped manager/employee assignments.",
    "derived_access.view": "View derived-access grants, status, orphans and dry-run results.",
    "derived_access.manage": "Manage derived-access suppressions, per-user reconcile and phase transitions.",
    "data_explorer.view": "Browse the platform's underlying tables in the read-only Data Explorer.",
}

_ROLES: dict[str, dict[str, str]] = {
    "org_wide_viewer": {
        "display_name": "Organisation-wide Viewer",
        "description": (
            "Manager-equivalent read of Dashboard, Assigned Team, Leave and Calendar across all "
            "external clients and teams. No Management capability. Excludes internal-bench and "
            "needs-review clients; date of birth is redacted."
        ),
    },
    "portal_content_editor": {
        "display_name": "Portal Content Editor",
        "description": (
            "Manage the Dashboard hero carousel and news content. "
            "No workforce data breadth unless separately assigned."
        ),
    },
    "portal_operations_manager": {
        "display_name": "Portal Operations Manager",
        "description": (
            "Monitor and trigger BambooHR synchronization, view derived-access state, and read the "
            "operational audit log. No security audit, no derived-access configuration."
        ),
    },
    "portal_administrator": {
        "display_name": "Portal Administrator",
        "description": (
            "Full portal administration. Holds every permission and unrestricted data scope. "
            "Replaces the legacy is_portal_admin flag."
        ),
    },
}

_ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "org_wide_viewer": (),
    "portal_content_editor": ("dashboard_content.view", "dashboard_content.manage"),
    "portal_operations_manager": (
        "sync.view",
        "sync.run",
        "operational_audit.view",
        "derived_access.view",
    ),
    "portal_administrator": tuple(_PERMISSIONS.keys()),
}


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("description", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_roles_key"), "roles", ["key"], unique=True)

    op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_permissions_key"), "permissions", ["key"], unique=True)

    op.create_table(
        "role_permissions",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("role_id", "permission_id"),
    )

    op.create_table(
        "user_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"]),
        sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        # Plain (non-partial) UNIQUE constraint - identical behaviour on
        # SQLite and Azure SQL. Exactly one row per (user_id, role_id) for
        # the table's lifetime; grant/revoke/re-grant are UPDATEs of that row
        # (see the migration module docstring + app/models/rbac.py::UserRole).
        sa.UniqueConstraint("user_id", "role_id", name="uq_user_roles_user_id_role_id"),
    )
    op.create_index(op.f("ix_user_roles_user_id"), "user_roles", ["user_id"], unique=False)
    op.create_index(op.f("ix_user_roles_role_id"), "user_roles", ["role_id"], unique=False)

    # ---- idempotent seed: permissions, roles, role_permissions edges ----
    # (user_roles is deliberately left empty - a later data migration backfills it)
    now = datetime.now(UTC)

    permissions_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("description", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    roles_table = sa.table(
        "roles",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("display_name", sa.String()),
        sa.column("description", sa.String()),
        sa.column("is_system", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )

    permission_ids: dict[str, uuid.UUID] = {key: uuid.uuid4() for key in _PERMISSIONS}
    op.bulk_insert(
        permissions_table,
        [
            {
                "id": permission_ids[key],
                "key": key,
                "description": description,
                "created_at": now,
                "updated_at": now,
            }
            for key, description in _PERMISSIONS.items()
        ],
    )

    role_ids: dict[str, uuid.UUID] = {key: uuid.uuid4() for key in _ROLES}
    op.bulk_insert(
        roles_table,
        [
            {
                "id": role_ids[key],
                "key": key,
                "display_name": meta["display_name"],
                "description": meta["description"],
                "is_system": True,
                "created_at": now,
                "updated_at": now,
            }
            for key, meta in _ROLES.items()
        ],
    )

    edges = [
        {
            "role_id": role_ids[role_key],
            "permission_id": permission_ids[permission_key],
            "created_at": now,
            "updated_at": now,
        }
        for role_key, permission_keys in _ROLE_PERMISSIONS.items()
        for permission_key in permission_keys
    ]
    if edges:
        op.bulk_insert(role_permissions_table, edges)


def downgrade() -> None:
    op.drop_table("user_roles")
    op.drop_table("role_permissions")
    op.drop_table("permissions")
    op.drop_table("roles")
