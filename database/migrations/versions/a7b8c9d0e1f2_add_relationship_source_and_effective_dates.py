"""add relationship source/effective-dating/actor columns

Role/relationship/source separation (see
docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md). Confirmed by repository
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
    op.add_column('manager_employee_assignments', sa.Column('granted_by_user_id', sa.Uuid(), nullable=True))
    op.add_column('manager_employee_assignments', sa.Column('revoked_by_user_id', sa.Uuid(), nullable=True))

    op.add_column('employee_bp_assignments', sa.Column('source', sa.String(length=32), nullable=False, server_default='PORTAL'))
    op.add_column('employee_bp_assignments', sa.Column('effective_start', sa.Date(), nullable=True))
    op.add_column('employee_bp_assignments', sa.Column('effective_end', sa.Date(), nullable=True))
    op.add_column('employee_bp_assignments', sa.Column('granted_by_user_id', sa.CHAR(32), nullable=True))
    op.add_column('employee_bp_assignments', sa.Column('revoked_by_user_id', sa.CHAR(32), nullable=True))


def downgrade() -> None:
    """Downgrade schema.

    employee_bp_assignments' granted_by_user_id/revoked_by_user_id columns
    are declared as ForeignKeyConstraint targets in this table's later
    recreation (see b3c4d5e6f7a8_drop_employee_bp_assignments.py's
    downgrade). Plain op.drop_column() on those two columns fails on
    SQLite - unlike SQL Server/Postgres, SQLite's ALTER TABLE DROP COLUMN
    refuses to drop a column that participates in a foreign key
    constraint (it has no equivalent to a real ALTER; it can only rebuild
    the whole table). batch_alter_table is Alembic's documented,
    dialect-safe way to do that rebuild - on SQLite it recreates the
    table with the constraint gone, and on every other dialect (mssql
    included) it transparently emits the exact same plain ALTER
    statements op.drop_column would have, so this changes nothing for a
    real Azure SQL downgrade.
    """
    with op.batch_alter_table('employee_bp_assignments') as batch_op:
        batch_op.drop_column('revoked_by_user_id')
        batch_op.drop_column('granted_by_user_id')
        batch_op.drop_column('effective_end')
        batch_op.drop_column('effective_start')
        batch_op.drop_column('source')

    op.drop_column('manager_employee_assignments', 'revoked_by_user_id')
    op.drop_column('manager_employee_assignments', 'granted_by_user_id')
    op.drop_column('manager_employee_assignments', 'effective_end')
    op.drop_column('manager_employee_assignments', 'effective_start')
    op.drop_column('manager_employee_assignments', 'source')

    op.drop_column('user_client_assignments', 'effective_end')
    op.drop_column('user_client_assignments', 'effective_start')
    op.drop_column('user_client_assignments', 'source')
