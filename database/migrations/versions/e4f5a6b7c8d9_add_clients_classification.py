"""add clients.classification (UAT Round 3 Dijital Team / Internal Bench split)

Revision ID: e4f5a6b7c8d9
Revises: c3d4e5f6a7b8
Create Date: 2026-08-20 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e4f5a6b7c8d9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'clients', sa.Column('classification', sa.String(length=32), nullable=False, server_default='external')
    )

    clients = sa.table(
        "clients",
        sa.column("id", sa.String),
        sa.column("source_key", sa.String),
        sa.column("is_internal_bench", sa.Boolean),
        sa.column("classification", sa.String),
    )

    # Every existing client row that was flagged is_internal_bench=True
    # before this migration is exactly the single ambiguous legacy
    # "Dijital Team" pseudo-client - it conflated genuine Dijital Team
    # staff and genuine bench staff under one row/flag. It cannot be
    # asserted as either bucket without real reconciliation evidence (see
    # apps/api/scripts/reconcile_dijital_team_classification.py), so it is
    # moved to classification="needs_review" and is_internal_bench is
    # flipped to False (a needs_review row must never present as Internal
    # Bench, and must never contribute to that count/filter/badge either).
    conn = op.get_bind()
    conn.execute(
        clients.update()
        .where(clients.c.is_internal_bench == sa.true())
        .values(classification='needs_review', is_internal_bench=False)
    )

    # Retire the legacy row's source_key so a future sync's upsert (which
    # matches by source_key) can never silently rematch and reclassify it
    # - a fresh sync always creates a brand-new, correctly-classified
    # "Dijital Team" or "Internal Bench" row instead (see
    # app/repositories/clients.py's needs_review guard and
    # app/integrations/bamboo/upsert_rules.py's renamed bench default).
    result = conn.execute(
        sa.text("SELECT id, source_key FROM clients WHERE classification = 'needs_review'")
    )
    for row in result:
        if row.source_key:
            conn.execute(
                sa.text("UPDATE clients SET source_key = :new_key WHERE id = :id"),
                {"new_key": f"{row.source_key}:legacy-needs-review", "id": row.id},
            )

    # Every other existing client row (never ambiguous) is explicitly
    # external - already covered by the column's server_default, restated
    # here only for clarity/auditability.


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('clients', 'classification')
