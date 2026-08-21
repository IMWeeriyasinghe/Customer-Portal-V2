"""drop employee_bp_assignments table

Schema cleanup (Task 10): the entire Diji Business Partner authorization
table/mechanism (EmployeeBPAssignment - app/models/assignment.py,
app/repositories/employee_bp_assignments.py, the
POST/PATCH /admin/employee-bp-assignments routes,
AdminUserDetailOut.bp_assignments, and the _bp_employee_ids() scope
resolver in app/services/scope.py) was removed entirely from the
codebase. Business Partner is now presented purely as a display concept,
read from the existing Employee.manager_name / Employee.manager_email
columns (already populated from BambooHR's "Reports To" field) - those
columns are untouched by this migration, they live on the employees
table, not here.

This migration drops the employee_bp_assignments table and its two
indexes (ix_employee_bp_assignments_employee_id,
ix_employee_bp_assignments_user_id). No other table has a foreign key
into employee_bp_assignments, so no other FK/index needs to change.

Revision ID: b3c4d5e6f7a8
Revises: a1b2c3d4e5f7
Create Date: 2026-08-21 00:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b3c4d5e6f7a8'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_index(op.f('ix_employee_bp_assignments_user_id'), table_name='employee_bp_assignments')
    op.drop_index(op.f('ix_employee_bp_assignments_employee_id'), table_name='employee_bp_assignments')
    op.drop_table('employee_bp_assignments')


def downgrade() -> None:
    """Downgrade schema - recreates the table structure only (same columns/
    types/constraints the EmployeeBPAssignment model had, matching the
    original create_table in d85362a3e05a_initial_lean_launch_schema.py
    plus the source/effective_start/effective_end/granted_by_user_id/
    revoked_by_user_id columns added by
    a7b8c9d0e1f2_add_relationship_source_and_effective_dates.py). This is
    schema-only: any data that existed in the table before the upgrade is
    NOT recoverable by this downgrade - the rows themselves are gone the
    moment upgrade() runs, so downgrading only restores an empty table
    with the correct shape, letting `alembic downgrade` never fail
    outright."""
    op.create_table(
        'employee_bp_assignments',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('employee_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('source', sa.String(length=32), nullable=False, server_default='PORTAL'),
        sa.Column('effective_start', sa.Date(), nullable=True),
        sa.Column('effective_end', sa.Date(), nullable=True),
        sa.Column('granted_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('revoked_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['revoked_by_user_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_employee_bp_assignments_employee_id'), 'employee_bp_assignments', ['employee_id'], unique=False
    )
    op.create_index(
        op.f('ix_employee_bp_assignments_user_id'), 'employee_bp_assignments', ['user_id'], unique=False
    )
