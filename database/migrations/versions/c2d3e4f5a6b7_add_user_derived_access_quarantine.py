"""add users.derived_access_quarantined_at

Identity fail-closed hardening for derived access. When an
identity-sensitive event is detected (verified Entra email changed,
duplicate normalized email, ambiguous identity, Entra binding mismatch),
the user's derived access is quarantined: compute_scope() ignores every
derived grant for that user until a subsequent reconciliation with a
clean, unambiguous, correctly-bound identity clears it. Direct
admin/pre-assignment grants are untouched.

Additive only. Downgrade drops the column.

Revision ID: c2d3e4f5a6b7
Revises: c1d2e3f4a5b6
Create Date: 2026-08-28 00:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c2d3e4f5a6b7'
down_revision: Union[str, Sequence[str], None] = 'c1d2e3f4a5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'users',
        sa.Column('derived_access_quarantined_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema. Plain drop_column - the column is nullable with
    no server_default and no FK, so no mssql_drop_default / batch rebuild
    is needed (verified against Azure SQL)."""
    op.drop_column('users', 'derived_access_quarantined_at')
