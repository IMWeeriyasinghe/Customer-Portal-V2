"""seed Team Visibility + Access Lookup granular permissions (2.10.0)

Data-only; no schema change. Inserts 4 new ``permissions`` rows and one
``role_permissions`` edge each to ``portal_administrator``, mirroring
``l8b9c0d1e2f3``'s exact shape (which this migration's idempotency/removal
pattern is copied from verbatim).

New keys (app/models/rbac.py):

- ``access_lookup.view`` - view Access Lookup's consolidated, read-only
  pre-login identity search and detail.
- ``team_assignments.view`` - view team-scoped manager/employee assignments,
  effective team composition, and prospective (pre-login) team previews.
- ``team_assignments.manage_assignments`` - add/remove a portal-curated team
  member, provisioned or pending pre-login.
- ``team_assignments.manage_exclusions`` - hide/restore a BambooHR-derived
  team member, provisioned or pending pre-login.

``team_assignments.manage`` (the pre-existing broad key) is NOT touched or
removed here - every endpoint this release re-gates keeps
``require_any_permission("team_assignments.manage", "<new_key>", ...)`` as a
backward-compatible transition path, exactly as ``access.manage`` was kept
when it was split in ``l8b9c0d1e2f3``. The legacy-grant backfill and the
non-grantable-set change are a separate, later migration/code change
(``q3a4b5c6d7e8`` + the accompanying application code), not this one -
seeding the catalogue here changes zero endpoint enforcement by itself.

Idempotent: any pre-existing row for these keys (and their role_permissions
edges) is removed first, then re-inserted. ``downgrade()`` removes them.

Revision ID: p2f3a4b5c6d7
Revises: o1e2f3a4b5c6
Create Date: 2026-10-04 00:00:00.000000

"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "p2f3a4b5c6d7"
down_revision: str | Sequence[str] | None = "o1e2f3a4b5c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ENTRIES: list[tuple[str, str]] = [
    (
        "access_lookup.view",
        "View Access Lookup's consolidated, read-only pre-login identity search and detail.",
    ),
    (
        "team_assignments.view",
        "View team-scoped manager/employee assignments, effective team composition, "
        "and prospective (pre-login) team previews.",
    ),
    (
        "team_assignments.manage_assignments",
        "Add or remove a portal-curated team member, provisioned or pending pre-login.",
    ),
    (
        "team_assignments.manage_exclusions",
        "Hide or restore a BambooHR-derived team member, provisioned or pending pre-login.",
    ),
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
