"""add audit_holds + cold-window / job-state columns on audit_retention_config

Completes the Phase 7 retention machinery (application side; no cloud
resource). Additive:
  * new ``audit_holds`` table (legal/investigation holds - a matching ACTIVE
    hold exempts a row from archive+purge forever);
  * ``audit_retention_config`` gains ``{auth,admin,operational}_cold_days``
    (additional time beyond the hot window before purge-eligibility),
    ``last_archived_at``, ``last_purged_at``.

No data rewrite. Existing config rows get the default cold windows
(+12mo / +6yr / +6mo) and NULL job timestamps. downgrade drops the table and
the columns (SQL Server: drop the auto-named DEFAULT constraints first).

Revision ID: g1a2b3c4d5e6
Revises: f9d0e1f2a3b4
Create Date: 2026-09-08 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "g1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "f9d0e1f2a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLD_COLS = ("auth_cold_days", "admin_cold_days", "operational_cold_days")
_TS_COLS = ("last_archived_at", "last_purged_at")

_DROP_DEFAULTS_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE audit_retention_config DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('audit_retention_config')
  AND c.name IN ('auth_cold_days','admin_cold_days','operational_cold_days');
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.create_table(
        "audit_holds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scope_kind", sa.String(length=16), nullable=False),
        sa.Column("scope_value", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("reason", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("placed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("placed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["placed_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["released_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.add_column(
        "audit_retention_config",
        sa.Column("auth_cold_days", sa.Integer(), nullable=False, server_default="365"),
    )
    op.add_column(
        "audit_retention_config",
        sa.Column("admin_cold_days", sa.Integer(), nullable=False, server_default="2190"),
    )
    op.add_column(
        "audit_retention_config",
        sa.Column("operational_cold_days", sa.Integer(), nullable=False, server_default="180"),
    )
    op.add_column(
        "audit_retention_config", sa.Column("last_archived_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "audit_retention_config", sa.Column("last_purged_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "mssql":
        op.execute(_DROP_DEFAULTS_TSQL)
        for col in (*_TS_COLS, *_COLD_COLS):
            op.drop_column("audit_retention_config", col)
    else:
        with op.batch_alter_table("audit_retention_config") as batch_op:
            for col in (*_TS_COLS, *_COLD_COLS):
                batch_op.drop_column(col)
    op.drop_table("audit_holds")
