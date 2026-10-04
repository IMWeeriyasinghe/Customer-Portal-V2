"""add portal_preassignment_team_exclusions (pre-login Team Visibility, v2.10.0)

Purely additive - one new table, no existing column/table/row is touched.

``TeamMemberExclusion`` (app/models/team_member_override.py, v2.7.0) lets a
Team-scoped Client Manager hide a BambooHR-derived employee from their
portal view, but it requires a real ``UserClientAssignment`` row, which can
only exist after that person has actually signed in once. A pending
TEAM_SCOPED CLIENT_MANAGER ``PortalPreassignment`` has no such row yet, so
there was previously no way to hide an unwanted BambooHR-derived employee
from a never-logged-in manager's prospective preview (the "Asha" scenario -
see the approved v2.10.0 plan, Part 1a).

``portal_preassignment_team_exclusions`` is the pre-login mirror of
``team_member_exclusions``, keyed to ``portal_preassignments.id`` instead of
``user_client_assignments.id`` - the same two-table precedent already
established by ``PortalPreassignmentEmployeeAssignment`` (pre-login) /
``ManagerEmployeeAssignment`` (post-login). It reuses the identical
ACTIVE/RESTORED status vocabulary (``EXCLUSION_STATUS_*`` from
``team_member_override.py``) rather than inventing a third lifecycle, and the
identical plain (non-partial) unique-constraint shape as
``team_member_exclusions`` - this table too never holds more than one row per
(portal_preassignment_id, employee_id) pair; hide/restore toggles the single
row's status rather than ever inserting a second row for the same pair, so a
DB-level unique constraint is safe on both SQLite and Azure SQL identically.

The table starts completely empty on deploy: no existing prospective
preview's effective team changes the moment this migration lands.

downgrade() drops the table outright - safe for the same reason
n0d1e2f3a4b5's downgrade() is: a hide/restore override has no existence
outside this table, so there is nothing destructive being "rolled back"
other than the table's own additive existence.

Revision ID: o1e2f3a4b5c6
Revises: n0d1e2f3a4b5
Create Date: 2026-10-04 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "o1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "n0d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DROP_DEFAULT_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE portal_preassignment_team_exclusions DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('portal_preassignment_team_exclusions')
  AND c.name = 'status';
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.create_table(
        "portal_preassignment_team_exclusions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("portal_preassignment_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="ACTIVE"),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("restored_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["portal_preassignment_id"], ["portal_preassignments.id"]),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["restored_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "portal_preassignment_id",
            "employee_id",
            name="uq_preassignment_team_exclusion_preassignment_employee",
        ),
    )
    op.create_index(
        "ix_portal_preassignment_team_exclusions_portal_preassignment_id",
        "portal_preassignment_team_exclusions",
        ["portal_preassignment_id"],
    )
    op.create_index(
        "ix_portal_preassignment_team_exclusions_employee_id",
        "portal_preassignment_team_exclusions",
        ["employee_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_portal_preassignment_team_exclusions_employee_id",
        table_name="portal_preassignment_team_exclusions",
    )
    op.drop_index(
        "ix_portal_preassignment_team_exclusions_portal_preassignment_id",
        table_name="portal_preassignment_team_exclusions",
    )

    bind = op.get_bind()
    if bind.dialect.name == "mssql":
        op.execute(_DROP_DEFAULT_TSQL)
    op.drop_table("portal_preassignment_team_exclusions")
