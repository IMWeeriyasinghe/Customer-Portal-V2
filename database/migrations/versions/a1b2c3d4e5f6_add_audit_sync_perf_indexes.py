"""add audit_events / sync_runs performance indexes

Additive, index-only. No schema/data change, no lock of note at this
table size. Supports the audit-log + sync-run lists (always ORDER BY
created_at / started_at DESC, id DESC) and their keyset pagination
predicate `ts < ? OR (ts = ? AND id < ?)`. downgrade drops them.

Revision ID: a1b2c3d4e5f6
Revises: c5e7f9a1b3d5
Create Date: 2026-09-08 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "c5e7f9a1b3d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_audit_events_created_at_id", "audit_events", ["created_at", "id"], unique=False
    )
    op.create_index(
        "ix_audit_events_actor_user_id_created_at",
        "audit_events",
        ["actor_user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_action_created_at", "audit_events", ["action", "created_at"], unique=False
    )
    op.create_index(
        "ix_sync_runs_started_at_id", "sync_runs", ["started_at", "id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_sync_runs_started_at_id", table_name="sync_runs")
    op.drop_index("ix_audit_events_action_created_at", table_name="audit_events")
    op.drop_index("ix_audit_events_actor_user_id_created_at", table_name="audit_events")
    op.drop_index("ix_audit_events_created_at_id", table_name="audit_events")
