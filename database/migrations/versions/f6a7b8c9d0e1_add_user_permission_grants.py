"""add user_permission_grants (per-user additive entitlement layer)

One new table. Additive, no backfill, no observable behaviour change on its
own: ``app/services/permissions.py::compute_permissions`` only starts reading
it once its ``|= direct grants`` line ships in the same release, and even then
an empty table changes nothing.

Roles stay the source of *default* capability (``ROLE_PERMISSIONS``, code-
defined). A row here only ever ADDS a permission key to one user's effective
set (grant-only - no per-user deny in this phase). ``permission_key`` is
validated in code against ``GRANTABLE_DIRECT_PERMISSIONS`` (the non-baseline
Management capabilities) - deliberately no FK to ``permissions`` so the code
catalogue stays the single source of truth (mirrors ``user_roles`` vs
``FIXED_GRANTABLE_ROLES``).

Plain (non-partial) ``UNIQUE(user_id, permission_key)`` - identical behaviour
on SQLite and Azure SQL. Exactly one row per pair for the table's lifetime;
grant / revoke / re-grant are UPDATEs of that one row (see
``app/models/rbac.py::UserPermissionGrant``). ``downgrade`` drops the table.

Revision ID: f6a7b8c9d0e1
Revises: a1b2c3d4e5f6
Create Date: 2026-09-08 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_permission_grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("permission_key", sa.String(length=64), nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.String(length=512), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "permission_key", name="uq_user_permission_grants_user_id_permission_key"
        ),
    )
    op.create_index(
        op.f("ix_user_permission_grants_user_id"), "user_permission_grants", ["user_id"], unique=False
    )
    op.create_index(
        op.f("ix_user_permission_grants_permission_key"),
        "user_permission_grants",
        ["permission_key"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_user_permission_grants_permission_key"), table_name="user_permission_grants")
    op.drop_index(op.f("ix_user_permission_grants_user_id"), table_name="user_permission_grants")
    op.drop_table("user_permission_grants")
