"""add client_managers and employee_client_assignment_managers

Normalized multiple-Client-Manager-per-client support
(docs/integrations/bamboohr/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md). Purely additive new
tables - no existing column is touched or dropped.

Revision ID: c9d0e1f2a3b4
Revises: b8c9d0e1f2a3
Create Date: 2026-08-20 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c9d0e1f2a3b4'
down_revision: Union[str, Sequence[str], None] = 'b8c9d0e1f2a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'client_managers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('client_id', sa.Uuid(), nullable=False),
        sa.Column('manager_name', sa.String(length=256), nullable=False, server_default=''),
        sa.Column('manager_email', sa.String(length=320), nullable=False, server_default=''),
        sa.Column('manager_email_normalized', sa.String(length=320), nullable=False, server_default=''),
        sa.Column('manager_phone', sa.String(length=64), nullable=False, server_default=''),
        sa.Column('source', sa.String(length=32), nullable=False, server_default='BAMBOO_HR'),
        sa.Column('source_key', sa.String(length=320), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['client_id'], ['clients.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_client_managers_client_id'), 'client_managers', ['client_id'], unique=False)
    op.create_index(
        op.f('ix_client_managers_manager_email_normalized'), 'client_managers', ['manager_email_normalized'],
        unique=False,
    )
    op.create_index(op.f('ix_client_managers_source_key'), 'client_managers', ['source_key'], unique=True)

    op.create_table(
        'employee_client_assignment_managers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('employee_client_assignment_id', sa.Uuid(), nullable=False),
        sa.Column('client_manager_id', sa.Uuid(), nullable=False),
        sa.Column('source', sa.String(length=32), nullable=False, server_default='BAMBOO_HR'),
        sa.Column('source_key', sa.String(length=320), nullable=False),
        sa.Column('is_current', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['employee_client_assignment_id'], ['employee_client_assignments.id']),
        sa.ForeignKeyConstraint(['client_manager_id'], ['client_managers.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_employee_client_assignment_managers_employee_client_assignment_id'),
        'employee_client_assignment_managers', ['employee_client_assignment_id'], unique=False,
    )
    op.create_index(
        op.f('ix_employee_client_assignment_managers_client_manager_id'),
        'employee_client_assignment_managers', ['client_manager_id'], unique=False,
    )
    op.create_index(
        op.f('ix_employee_client_assignment_managers_source_key'),
        'employee_client_assignment_managers', ['source_key'], unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('employee_client_assignment_managers')
    op.drop_table('client_managers')
