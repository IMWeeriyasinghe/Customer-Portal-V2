"""add Reports To (BP) identity and per-assignment Client Manager fields

BambooHR mapping correction (docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md):
employees.manager_name/manager_email were always empty because the sync
requested them via field IDs that only exist on the Client Details TABLE
(4562/4589/4590/4591), never as valid "Portal Employee Sync" custom-report
fields. This migration adds the columns needed for the corrected mapping:
Employee.manager_bamboo_id (stable Reports To identity) and five new
per-CLIENT-ENGAGEMENT columns on employee_client_assignments for the
genuinely per-client Client Manager/work-pattern/holiday-calendar values.

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-08-20 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b8c9d0e1f2a3'
down_revision: Union[str, Sequence[str], None] = 'a7b8c9d0e1f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('employees', sa.Column('manager_bamboo_id', sa.String(length=32), nullable=False, server_default=''))

    op.add_column('employee_client_assignments', sa.Column('client_manager_name', sa.String(length=256), nullable=False, server_default=''))
    op.add_column('employee_client_assignments', sa.Column('client_manager_email', sa.String(length=320), nullable=False, server_default=''))
    op.add_column('employee_client_assignments', sa.Column('client_manager_phone', sa.String(length=64), nullable=False, server_default=''))
    op.add_column('employee_client_assignments', sa.Column('work_pattern', sa.String(length=256), nullable=False, server_default=''))
    op.add_column('employee_client_assignments', sa.Column('public_holiday_calendar', sa.String(length=256), nullable=False, server_default=''))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('employee_client_assignments', 'public_holiday_calendar')
    op.drop_column('employee_client_assignments', 'work_pattern')
    op.drop_column('employee_client_assignments', 'client_manager_phone')
    op.drop_column('employee_client_assignments', 'client_manager_email')
    op.drop_column('employee_client_assignments', 'client_manager_name')

    op.drop_column('employees', 'manager_bamboo_id')
