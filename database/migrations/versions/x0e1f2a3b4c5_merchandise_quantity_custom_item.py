"""merchandise_requests: quantity + custom_item_name, widen comment (2.17.2)

Additive and non-destructive:
- quantity INTEGER NOT NULL DEFAULT 1 - existing rows (all recorded as a
  single item) read back as 1.
- custom_item_name NVARCHAR(120) NULL - only used by the "other" (Other /
  Custom Request) catalogue category.
- comment widened NVARCHAR(500) -> NVARCHAR(2000) ("additional details /
  special requirements"); widening never truncates existing values.

Guarded: each column is added/widened only when needed, so a re-run is a
no-op. Downgrade REFUSES (RuntimeError) once any row uses a value the old
schema cannot hold (quantity <> 1, a custom item name, or a comment longer
than 500 characters); otherwise it drops the two columns and narrows comment.

Revision ID: x0e1f2a3b4c5
Revises: w9d0e1f2a3b4
Create Date: 2026-11-18 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "x0e1f2a3b4c5"
down_revision: str | Sequence[str] | None = "w9d0e1f2a3b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "merchandise_requests"


def _columns() -> dict[str, dict]:
    return {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns(_TABLE)}


def upgrade() -> None:
    cols = _columns()
    comment_len = getattr(cols["comment"]["type"], "length", None)
    with op.batch_alter_table(_TABLE) as batch:
        if "quantity" not in cols:
            batch.add_column(sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"))
        if "custom_item_name" not in cols:
            batch.add_column(sa.Column("custom_item_name", sa.Unicode(120), nullable=True))
        if comment_len is not None and comment_len < 2000:
            batch.alter_column(
                "comment", existing_type=sa.Unicode(comment_len), type_=sa.Unicode(2000), existing_nullable=True
            )


def downgrade() -> None:
    bind = op.get_bind()
    cols = _columns()
    checks = []
    if "quantity" in cols:
        checks.append("quantity <> 1")
    if "custom_item_name" in cols:
        checks.append("custom_item_name IS NOT NULL")
    checks.append("LEN(comment) > 500" if bind.dialect.name == "mssql" else "LENGTH(comment) > 500")
    blocking = bind.execute(sa.text(f"SELECT COUNT(*) FROM {_TABLE} WHERE {' OR '.join(checks)}")).scalar() or 0
    if blocking:
        raise RuntimeError(
            f"Refusing to downgrade: {blocking} merchandise request(s) use a quantity, custom item name or "
            "details longer than 500 characters that the previous schema cannot hold."
        )
    with op.batch_alter_table(_TABLE) as batch:
        batch.alter_column("comment", existing_type=sa.Unicode(2000), type_=sa.Unicode(500), existing_nullable=True)
        if "custom_item_name" in cols:
            batch.drop_column("custom_item_name")
        if "quantity" in cols:
            batch.drop_column("quantity", mssql_drop_default=True)
