"""merchandise_requests.details - optional category-specific details (2.19.0)

Additive and non-destructive: one nullable JSON column holding validated
category-specific details ({"size": "M", "colour": "Navy", ...}). Existing
rows keep NULL ("no details"). JSON is NVARCHAR(MAX) on Azure SQL and TEXT on
SQLite; the application validates the content, the database stores it.

Guarded: added only when absent. Downgrade REFUSES (RuntimeError) while any
row holds details; otherwise it drops the column.

Revision ID: y1f2a3b4c5d6
Revises: x0e1f2a3b4c5
Create Date: 2026-11-18 18:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "y1f2a3b4c5d6"
down_revision: str | Sequence[str] | None = "x0e1f2a3b4c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "merchandise_requests"


def _has_details() -> bool:
    return "details" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_TABLE)}


def upgrade() -> None:
    if not _has_details():
        with op.batch_alter_table(_TABLE) as batch:
            batch.add_column(sa.Column("details", sa.JSON(), nullable=True))


def downgrade() -> None:
    if not _has_details():
        return
    used = op.get_bind().execute(sa.text(f"SELECT COUNT(*) FROM {_TABLE} WHERE details IS NOT NULL")).scalar() or 0
    if used:
        raise RuntimeError(
            f"Refusing to downgrade: {used} merchandise request(s) hold category details the previous schema "
            "cannot store."
        )
    with op.batch_alter_table(_TABLE) as batch:
        batch.drop_column("details")
