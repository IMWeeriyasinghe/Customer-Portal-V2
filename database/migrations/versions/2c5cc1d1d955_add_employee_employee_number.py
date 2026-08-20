"""add employee employee_number

Revision ID: 2c5cc1d1d955
Revises: c9d0e1f2a3b4
Create Date: 2026-08-20 12:42:59.143638

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2c5cc1d1d955'
down_revision: Union[str, Sequence[str], None] = 'c9d0e1f2a3b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Company Employee Number (BambooHR "employeeNumber" standard field) -
    # a distinct identifier from employees.bamboo_employee_id (BambooHR's
    # own internal record id). See app/models/employee.py's comment and
    # docs/BAMBOO_MAPPING.md.
    op.add_column(
        'employees', sa.Column('employee_number', sa.String(length=32), nullable=False, server_default='')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('employees', 'employee_number')
