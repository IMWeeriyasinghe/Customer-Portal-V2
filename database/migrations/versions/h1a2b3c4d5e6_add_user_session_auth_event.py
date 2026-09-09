"""add user_sessions.auth_event / last_auth_at / renewal_count

Session/sign-in audit correction (2.3.0). Three additive columns on
user_sessions plus an index for the "newest open row" lookup:

  * auth_event   VARCHAR(16) NOT NULL DEFAULT ''  - how the row was last
    established: 'interactive' (claim-backed sign-in), 'portal_session'
    (hint-only establishment), 'reauth' (a newer auth_time superseded the
    prior row), 'renew' (a silent token renewal touched it), 'dev'.
  * last_auth_at DATETIMEOFFSET NULL              - the auth instant
    (auth_time claim, when trusted) this row corresponds to. A newer value
    for the same session key means a genuinely new sign-in.
  * renewal_count INT NOT NULL DEFAULT 0          - count of silent renewals
    observed against this row (never an audited sign-in).

Existing rows get '' / NULL / 0. downgrade drops the columns (dropping the
auto-named SQL Server DEFAULT constraints first) + the index.

Revision ID: h1a2b3c4d5e6
Revises: g1a2b3c4d5e6
Create Date: 2026-09-09 05:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "g1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DROP_DEFAULTS_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE user_sessions DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('user_sessions')
  AND c.name IN ('auth_event', 'renewal_count');
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.add_column(
        "user_sessions",
        sa.Column("auth_event", sa.String(length=16), nullable=False, server_default=""),
    )
    op.add_column(
        "user_sessions",
        sa.Column("last_auth_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "user_sessions",
        sa.Column("renewal_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_user_sessions_user_id_ended_at",
        "user_sessions",
        ["user_id", "ended_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_sessions_user_id_ended_at", table_name="user_sessions")
    if op.get_bind().dialect.name == "mssql":
        op.execute(_DROP_DEFAULTS_TSQL)
        op.drop_column("user_sessions", "renewal_count")
        op.drop_column("user_sessions", "last_auth_at")
        op.drop_column("user_sessions", "auth_event")
    else:
        with op.batch_alter_table("user_sessions") as batch_op:
            batch_op.drop_column("renewal_count")
            batch_op.drop_column("last_auth_at")
            batch_op.drop_column("auth_event")
