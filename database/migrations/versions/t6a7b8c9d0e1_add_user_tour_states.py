"""add user_tour_states (Phase 1 guided product tours)

One new additive table - per-user progress on a developer-defined product
tour. One row per (user_id, tour_id); "never_shown" is a read-path-only
status and is never persisted to this table. Fully reversible: a plain
DROP TABLE, no data to preserve on downgrade.

Revision ID: t6a7b8c9d0e1
Revises: s5f6a7b8c9d0
Create Date: 2026-10-13 10:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "t6a7b8c9d0e1"
down_revision: Union[str, Sequence[str], None] = "s5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_tour_states",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tour_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="offered"),
        sa.Column("last_step_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "tour_id", name="uq_user_tour_states_user_id_tour_id"),
    )
    op.create_index("ix_user_tour_states_user_id", "user_tour_states", ["user_id"])
    op.create_index("ix_user_tour_states_tour_id", "user_tour_states", ["tour_id"])


def downgrade() -> None:
    op.drop_index("ix_user_tour_states_tour_id", table_name="user_tour_states")
    op.drop_index("ix_user_tour_states_user_id", table_name="user_tour_states")
    op.drop_table("user_tour_states")
