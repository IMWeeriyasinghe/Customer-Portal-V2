"""seed granular Access & Relationships + Preassignments permissions (2.5.0)

Splits access.manage into per-area view/manage pairs (Users, Relationships,
Effective Access) and gives Portal Preassignments its own dedicated pair,
independent of both access.manage and team_assignments.manage. Inserts 8
new rows into ``permissions`` and one ``role_permissions`` edge each to
``portal_administrator`` (mirrors the seed pattern in ``a0b1c2d3e4f5`` /
``h3c4d5e6f7a8`` / ``app/repositories/rbac.py``). Data-only; no schema
change. Idempotent: any pre-existing row for these keys (and their edges)
is removed first, then re-inserted. ``downgrade`` removes them.

access.manage itself is NOT touched or removed here - every endpoint this
release re-gates keeps require_any_permission("access.manage", "<new_key>")
as a backward-compatible transition path; retiring the literal string is a
separate, later change.

access_effective.manage is deliberately excluded from direct-grant
eligibility in code (app/models/rbac.py::NON_GRANTABLE_PERMISSIONS) even
though it is seeded here like the others - the mutation endpoints it gates
additionally hard-require the portal_administrator role
(_require_actor_is_portal_administrator), so it is never independently
useful to a non-Portal-Administrator; it still needs a permissions row so
portal_administrator's ALL_PERMISSIONS inheritance and the route's
require_any_permission check both resolve correctly.

Revision ID: l8b9c0d1e2f3
Revises: k7a8b9c0d1e2
Create Date: 2026-09-30 00:00:00.000000

"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "l8b9c0d1e2f3"
down_revision: str | Sequence[str] | None = "k7a8b9c0d1e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ENTRIES: list[tuple[str, str]] = [
    ("access_users.view", "View the portal users list and detail."),
    (
        "access_users.manage",
        "Deactivate/reactivate portal users and promote/demote Portal Administrator status.",
    ),
    (
        "access_relationships.view",
        "View client relationships (Client User / Client Manager / Diji CS assignments).",
    ),
    ("access_relationships.manage", "Grant and revoke client relationships."),
    (
        "access_effective.view",
        "View a user's effective permissions (role-derived and directly granted).",
    ),
    (
        "access_effective.manage",
        "Grant or revoke one individual capability grant. Portal-Administrator-only in practice: "
        "the mutation endpoints also hard-require the portal_administrator role, so this key is "
        "never independently grantable to anyone else.",
    ),
    (
        "preassignments.view",
        "View Portal Preassignments (approved access intent before first Entra login).",
    ),
    ("preassignments.manage", "Create, update and revoke Portal Preassignments."),
]


def _delete_existing(key: str) -> None:
    # "key" is a reserved word in T-SQL - bracket-quote it (SQLite accepts
    # the same [ ] quoting, so this stays dialect-portable).
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE [key] = :k)"
        ).bindparams(k=key)
    )
    op.execute(sa.text("DELETE FROM permissions WHERE [key] = :k").bindparams(k=key))


def upgrade() -> None:
    for key, _ in _ENTRIES:
        _delete_existing(key)

    now = datetime.now(UTC)
    permissions_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("key", sa.String()),
        sa.column("description", sa.String()),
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

    admin_role_id = op.get_bind().execute(
        sa.text("SELECT id FROM roles WHERE [key] = 'portal_administrator'")
    ).scalar()
    if admin_role_id is not None and not isinstance(admin_role_id, uuid.UUID):
        admin_role_id = uuid.UUID(str(admin_role_id))

    for key, description in _ENTRIES:
        perm_id = uuid.uuid4()
        op.bulk_insert(
            permissions_table,
            [{"id": perm_id, "key": key, "description": description, "created_at": now, "updated_at": now}],
        )
        if admin_role_id is not None:
            op.bulk_insert(
                role_permissions_table,
                [
                    {
                        "role_id": admin_role_id,
                        "permission_id": perm_id,
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )


def downgrade() -> None:
    for key, _ in _ENTRIES:
        _delete_existing(key)
