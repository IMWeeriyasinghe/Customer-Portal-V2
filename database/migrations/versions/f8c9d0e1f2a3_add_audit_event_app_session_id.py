"""add audit_events.app_session_id

One new NOT NULL VARCHAR(64) column, default ''. Correlates an audit row to
the application session (user_sessions.id) it happened in, when known - the
audit UI can then show "in session <short id>". Deliberately NOT a hard FK: a
session row may be pruned by retention long before its audit rows. Existing
rows get ''. downgrade drops the column (dropping the auto-named SQL Server
DEFAULT constraint first).

Revision ID: f8c9d0e1f2a3
Revises: f7b8c9d0e1f2
Create Date: 2026-09-08 12:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f8c9d0e1f2a3"
down_revision: Union[str, Sequence[str], None] = "f7b8c9d0e1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DROP_DEFAULT_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE audit_events DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('audit_events') AND c.name = 'app_session_id';
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.add_column(
        "audit_events",
        sa.Column("app_session_id", sa.String(length=64), nullable=False, server_default=""),
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "mssql":
        op.execute(_DROP_DEFAULT_TSQL)
        op.drop_column("audit_events", "app_session_id")
    else:
        with op.batch_alter_table("audit_events") as batch_op:
            batch_op.drop_column("app_session_id")
