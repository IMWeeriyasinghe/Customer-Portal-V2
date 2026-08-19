"""add relationship source/effective-dating/actor columns

Role/relationship/source separation (see
docs/ROLE_RELATIONSHIP_ARCHITECTURE.md). Confirmed by repository
investigation: every existing row in these three tables is portal-created
(BambooHR sync never writes to them) - server_default='PORTAL' correctly
backfills every pre-existing row with no data loss.

Revision ID: a7b8c9d0e1f2
Revises: f5a6b7c8d9e0
Create Date: 2026-08-20 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7b8c9d0e1f2'
down_revision: Union[str, Sequence[str], None] = 'f5a6b7c8d9e0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('user_client_assignments', sa.Column('source', sa.String(length=32), nullable=False, server_default='PORTAL'))
    op.add_column('user_client_assignments', sa.Column('effective_start', sa.Date(), nullable=True))
    op.add_column('user_client_assignments', sa.Column('effective_end', sa.Date(), nullable=True))

    op.add_column('manager_employee_assignments', sa.Column('source', sa.String(length=32), nullable=False, server_default='PORTAL'))
    op.add_column('manager_employee_assignments', sa.Column('effective_start', sa.Date(), nullable=True))
    op.add_column('manager_employee_assignments', sa.Column('effective_end', sa.Date(), nullable=True))
    op.add_column('manager_employee_assignments', sa.Column('granted_by_user_id', sa.CHAR(32), nullable=True))
    op.add_column('manager_employee_assignments', sa.Column('revoked_by_user_id', sa.CHAR(32), nullable=True))

    op.add_column('employee_bp_assignments', sa.Column('source', sa.String(length=32), nullable=False, server_default='PORTAL'))
    op.add_column('employee_bp_assignments', sa.Column('effective_start', sa.Date(), nullable=True))
    op.add_column('employee_bp_assignments', sa.Column('effective_end', sa.Date(), nullable=True))
    op.add_column('employee_bp_assignments', sa.Column('granted_by_user_id', sa.CHAR(32), nullable=True))
    op.add_column('employee_bp_assignments', sa.Column('revoked_by_user_id', sa.CHAR(32), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('employee_bp_assignments', 'revoked_by_user_id')
    op.drop_column('employee_bp_assignments', 'granted_by_user_id')
    op.drop_column('employee_bp_assignments', 'effective_end')
    op.drop_column('employee_bp_assignments', 'effective_start')
    op.drop_column('employee_bp_assignments', 'source')

    op.drop_column('manager_employee_assignments', 'revoked_by_user_id')
    op.drop_column('manager_employee_assignments', 'granted_by_user_id')
    op.drop_column('manager_employee_assignments', 'effective_end')
    op.drop_column('manager_employee_assignments', 'effective_start')
    op.drop_column('manager_employee_assignments', 'source')

    op.drop_column('user_client_assignments', 'effective_end')
    op.drop_column('user_client_assignments', 'effective_start')
    op.drop_column('user_client_assignments', 'source')
