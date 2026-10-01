"""add portal_preassignments.manager_scope + portal_preassignment_employee_assignments

Team-Scoped Client Manager Pre-assignments (v2.6.0). Additive, no backfill:

  * ``portal_preassignments`` gains a nullable ``manager_scope`` VARCHAR(16)
    column (CLIENT_WIDE | TEAM_SCOPED | NULL). Only meaningful when
    ``intended_role`` is CLIENT_MANAGER. Existing rows are left NULL -
    app/services/provisioning.py interprets a NULL manager_scope on a
    CLIENT_MANAGER row as CLIENT_WIDE at conversion time (the historical,
    pre-this-release behaviour), so no existing pending pre-assignment's
    eventual outcome changes. This is a deliberate code-level compatibility
    decision, not a data rewrite - see that module's docstring.

  * New ``portal_preassignment_employee_assignments`` table: one row per
    team member an admin selects for a pending Team-scoped Client Manager
    pre-assignment, before that manager's first sign-in. Normalized (no
    comma-separated/JSON id list), with FKs to both
    ``portal_preassignments`` and ``employees``, an ACTIVE/REVOKED status
    column (mirrors app/models/assignment.py's ManagerEmployeeAssignment
    convention) and created_by/revoked_by actor columns for audit. A
    partial-unique-equivalent (one ACTIVE row per
    (portal_preassignment_id, employee_id) pair) is enforced at the
    repository layer, matching this codebase's existing convention for
    UserClientAssignment/ManagerEmployeeAssignment (see those models'
    docstrings for why not a DB-level filtered unique index - SQLite/Azure
    SQL express filtered uniqueness differently).

No existing table, column, or row is touched or removed. No existing
provisioned relationship/team assignment is affected.

downgrade() reverses both additive changes (drop table, drop column) - safe
because nothing here is ever the sole copy of data created by this release
(a converted relationship lives in UserClientAssignment /
ManagerEmployeeAssignment, untouched by this migration).

Revision ID: m9c0d1e2f3a4
Revises: l8b9c0d1e2f3
Create Date: 2026-10-02 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "m9c0d1e2f3a4"
down_revision: Union[str, Sequence[str], None] = "l8b9c0d1e2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DROP_DEFAULT_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE portal_preassignment_employee_assignments DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('portal_preassignment_employee_assignments')
  AND c.name = 'status';
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.add_column(
        "portal_preassignments",
        sa.Column("manager_scope", sa.String(length=16), nullable=True),
    )

    op.create_table(
        "portal_preassignment_employee_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("portal_preassignment_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["portal_preassignment_id"], ["portal_preassignments.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_ppea_preassignment_id",
        "portal_preassignment_employee_assignments",
        ["portal_preassignment_id"],
    )
    op.create_index(
        "ix_ppea_employee_id",
        "portal_preassignment_employee_assignments",
        ["employee_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_ppea_employee_id", table_name="portal_preassignment_employee_assignments")
    op.drop_index("ix_ppea_preassignment_id", table_name="portal_preassignment_employee_assignments")

    bind = op.get_bind()
    if bind.dialect.name == "mssql":
        op.execute(_DROP_DEFAULT_TSQL)
    op.drop_table("portal_preassignment_employee_assignments")

    with op.batch_alter_table("portal_preassignments") as batch_op:
        batch_op.drop_column("manager_scope")
