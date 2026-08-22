"""add sync_locks table and sync_runs.source column

Supports the automated 6-hourly BambooHR sync (in-process scheduler):
sync_locks is a single-row mutual-exclusion lock so a scheduled run and a
manual "Run sync now" can never execute concurrently, regardless of how
many gunicorn workers or App Service instances are running. sync_runs
gains a `source` column ("manual" | "scheduled") so both surfaces are
distinguishable in the Admin UI's run history.

Revision ID: 2f7a3e8f2f3b
Revises: b3c4d5e6f7a8
Create Date: 2026-08-22 06:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '2f7a3e8f2f3b'
down_revision: str | Sequence[str] | None = 'b3c4d5e6f7a8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'sync_locks',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('locked_by', sa.String(length=64), nullable=False, server_default=''),
        sa.PrimaryKeyConstraint('id'),
    )
    # The single lock row this table will ever hold - application code
    # only ever UPDATEs it (compare-and-set on locked_at), never INSERTs,
    # so it must exist from the moment this migration runs.
    sync_locks = sa.table(
        'sync_locks',
        sa.column('id', sa.String),
        sa.column('locked_at', sa.DateTime),
        sa.column('locked_by', sa.String),
    )
    op.bulk_insert(sync_locks, [{'id': 'bamboo_sync', 'locked_at': None, 'locked_by': ''}])

    op.add_column('sync_runs', sa.Column('source', sa.String(length=16), nullable=False, server_default='manual'))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('sync_runs', 'source', mssql_drop_default=True)
    op.drop_table('sync_locks')
