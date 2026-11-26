"""add team_member_exclusions (BambooHR Team Defaults with Portal Add/Hide Overrides)

v2.7.0. Purely additive - one new table, no existing column/table/row is
touched. Gives a Team-scoped Client Manager's portal view a way to "hide" a
BambooHR-derived (or portal-added) employee without ever writing to
BambooHR and without affecting any other manager/client relationship.
Portal-added membership itself needed no new table - it already exists as
ManagerEmployeeAssignment, already unioned into the TEAM_SCOPED branch of
app/services/scope.py::compute_scope(); this migration only adds the
missing "exclude" side.

``team_member_exclusions``: one mutable row per
(user_client_assignment_id, employee_id) pair.

  * ``status`` ACTIVE (the hide is in force) | RESTORED (reversed - history
    kept, the row is never deleted so "who hid/restored what and when"
    stays queryable).
  * A plain (non-partial) unique constraint on
    (user_client_assignment_id, employee_id) is safe here - unlike
    UserClientAssignment/ManagerEmployeeAssignment, this table never holds
    more than one row per pair (hide/restore toggles the single row's
    status rather than inserting a new row), so no SQLite/Azure-SQL
    filtered-index portability concern applies; see the model's docstring.
  * ``reason`` is optional free text (admin note), never required.
  * ``created_by_user_id`` / ``restored_by_user_id`` / ``restored_at``
    give actor attribution for both halves of the lifecycle, mirroring the
    granted_by/revoked_by convention already used by
    ManagerEmployeeAssignment and PortalPreassignmentEmployeeAssignment.

The table starts completely empty on deploy: no existing user's effective
team changes the moment this migration lands (Required behaviour §1 - "the
migration must not create exclusions or alter active team scope
automatically").

downgrade() drops the table outright - safe because nothing here is ever
the sole copy of data created anywhere else; a hide/restore override has no
existence outside this table, so there is nothing destructive being
"rolled back" other than the overrides table's own additive existence.

Revision ID: n0d1e2f3a4b5
Revises: m9c0d1e2f3a4
Create Date: 2026-10-02 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "n0d1e2f3a4b5"
down_revision: Union[str, Sequence[str], None] = "m9c0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DROP_DEFAULT_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE team_member_exclusions DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('team_member_exclusions')
  AND c.name = 'status';
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.create_table(
        "team_member_exclusions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_client_assignment_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("restored_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_client_assignment_id"], ["user_client_assignments.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["restored_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_client_assignment_id", "employee_id", name="uq_team_member_exclusion_assignment_employee"
        ),
    )
    op.create_index(
        "ix_team_member_exclusions_user_client_assignment_id",
        "team_member_exclusions",
        ["user_client_assignment_id"],
    )
    op.create_index(
        "ix_team_member_exclusions_employee_id",
        "team_member_exclusions",
        ["employee_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_team_member_exclusions_employee_id", table_name="team_member_exclusions")
    op.drop_index("ix_team_member_exclusions_user_client_assignment_id", table_name="team_member_exclusions")

    bind = op.get_bind()
    if bind.dialect.name == "mssql":
        op.execute(_DROP_DEFAULT_TSQL)
    op.drop_table("team_member_exclusions")
