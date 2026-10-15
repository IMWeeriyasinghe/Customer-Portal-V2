"""add employee employee_number and manager_employee_number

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
    """
    Upgrade schema.

    Adds two identifiers, both nullable-in-spirit (empty string is the
    "no value" sentinel used throughout this codebase, matching every
    other blank-default string column here - never NULL, never a
    fallback to bamboo_employee_id):

    - employees.employee_number: Company Employee Number (BambooHR
      "employeeNumber" standard field) - a distinct identifier from
      employees.bamboo_employee_id (BambooHR's own internal record id).
      See app/models/employee.py's comment and docs/integrations/bamboohr/BAMBOO_MAPPING.md.
    - employees.manager_employee_number: the reporting supervisor's OWN
      ordinary employee_number (resolved via manager_bamboo_id -> that
      supervisor's employee record - never a special "manager number"
      field, since BambooHR has none).

    Deliberately NOT unique/NOT NULL at the database level yet: legacy/
    blank employee_number values are expected on first backfill (an
    employee BambooHR has no Employee Number configured for), and a
    hard uniqueness constraint would incorrectly reject multiple blank
    ("") rows. ix_employees_employee_number is added as a plain
    (non-unique) index now, to support fast lookup/search immediately;
    a real uniqueness constraint on confirmed-nonblank values is a
    follow-up migration once real data has been backfilled and verified
    duplicate-free (see docs/integrations/bamboohr/BAMBOO_MAPPING.md's migration strategy
    note) - adding it here, before that verification, could silently
    fail an upgrade against real data with a genuine duplicate.
    """
    op.add_column(
        'employees', sa.Column('employee_number', sa.String(length=32), nullable=False, server_default='')
    )
    op.add_column(
        'employees', sa.Column('manager_employee_number', sa.String(length=32), nullable=False, server_default='')
    )
    op.create_index('ix_employees_employee_number', 'employees', ['employee_number'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_employees_employee_number', table_name='employees')
    op.drop_column('employees', 'manager_employee_number')
    op.drop_column('employees', 'employee_number')
