"""add user_announcement_reads (What's New acknowledgement, 2.22.0)

One new additive table: which What's New feature announcements a user has
acknowledged. One row per (user_id, announcement_id), enforced by a unique
constraint, so an acknowledgement is idempotent. Kept separate from
user_tour_states on purpose: acknowledging an announcement and completing a
guided tour are different things.

Guarded: the table and its index are created only when absent, so a re-run
is a no-op. Downgrade drops the table. The rows are only read markers, so
losing them means users see "New" again and nothing else.

Revision ID: a3b4c5d6e7f8
Revises: z2a3b4c5d6e7
Create Date: 2026-11-21 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a3b4c5d6e7f8"
down_revision: Union[str, Sequence[str], None] = "z2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "user_announcement_reads"
_INDEX = "ix_user_announcement_reads_user_id"


def _has_table() -> bool:
    return sa.inspect(op.get_bind()).has_table(_TABLE)


def upgrade() -> None:
    if _has_table():
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("announcement_id", sa.String(length=128), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "announcement_id", name="uq_user_announcement_reads_user_announcement"),
    )
    op.create_index(_INDEX, _TABLE, ["user_id"])


def downgrade() -> None:
    if not _has_table():
        return
    op.drop_index(_INDEX, table_name=_TABLE)
    op.drop_table(_TABLE)
