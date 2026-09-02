"""add users.is_protected and mark the protected system owner

Adds ``users.is_protected`` - the permanently protected Portal
Administrator flag (see ``app/core/protected_admin.py``). A protected user
cannot be demoted, deactivated or deleted through the API/UI, and another
admin cannot clear this flag.

Data step (idempotent): mark the existing system-owner row
(``Madushanka.Weeriyasinghe@dijitalteam.com`` / Entra oid
``c917def8-ce81-4a38-a541-6f3fd1f21347``) as protected + active + Portal
Admin. Matches on normalised email OR Entra object id, so it works
regardless of which identity anchor a given environment's row carries,
and affects 0 rows harmlessly where the owner has not signed in yet
(``get_or_provision_user`` then re-applies protection on first login).

Additive only. Cross-dialect: plain ``add_column`` on SQLite and SQL
Server; the downgrade drops the auto-named DEFAULT constraint on SQL
Server before dropping the column.

Revision ID: f2a3b4c5d6e7
Revises: e2f3a4b5c6d7
Create Date: 2026-09-02 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f2a3b4c5d6e7"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OWNER_EMAIL_NORMALIZED = "madushanka.weeriyasinghe@dijitalteam.com"
_OWNER_ENTRA_OID = "c917def8-ce81-4a38-a541-6f3fd1f21347"

_DROP_DEFAULT_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE users DROP CONSTRAINT ' + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('users') AND c.name = 'is_protected';
IF @sql <> N'' EXEC sp_executesql @sql;
"""


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_protected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    # Idempotent data step: protect the known system-owner row if present.
    op.execute(
        sa.text(
            "UPDATE users SET is_protected = 1, is_portal_admin = 1, is_active = 1 "
            "WHERE lower(email_normalized) = :email OR entra_object_id = :oid"
        ).bindparams(email=_OWNER_EMAIL_NORMALIZED, oid=_OWNER_ENTRA_OID)
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "mssql":
        op.execute(_DROP_DEFAULT_TSQL)
        op.drop_column("users", "is_protected")
    else:
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("is_protected")
