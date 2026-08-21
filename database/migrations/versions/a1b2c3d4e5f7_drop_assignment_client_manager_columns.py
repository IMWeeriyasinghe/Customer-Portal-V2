"""drop redundant client_manager_name/_email/_phone from employee_client_assignments

Schema cleanup (Task 7): these three per-assignment text columns were a
denormalized duplicate of data the normalized Client Manager
relationship already owns (client_managers +
employee_client_assignment_managers, populated from the exact same
BambooHR Client Details row during sync - see
app/services/sync/stages.py's sync_employee_client_assignments_stage).
Confirmed via full-repo search before this migration: no Pydantic
schema, API response, or frontend code reads these columns - they were
written by the sync pipeline and never read back by anything. Ordinary
client info for an assignment is read via client_id -> Client; the
Client Manager USER relationship comes from UserClientAssignment
(assignment_type=CLIENT_MANAGER), never from these raw text columns.

Every other column on employee_client_assignments (client_name via
client_id, employee_id, assignment dates/status, source_key,
work_pattern, public_holiday_calendar) is untouched.

Revision ID: a1b2c3d4e5f7
Revises: f1a2b3c4d5e6
Create Date: 2026-08-21 00:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f7'
down_revision: Union[str, Sequence[str], None] = 'f1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # mssql_drop_default=True: SQL Server auto-creates a DEFAULT constraint
    # object for each server_default column, and DROP COLUMN fails unless
    # that constraint is dropped first - Alembic's mssql dialect does this
    # for us when told to. A no-op on every other dialect (sqlite/postgres
    # drop the constraint implicitly), so this doesn't change dev/test
    # behavior.
    op.drop_column('employee_client_assignments', 'client_manager_phone', mssql_drop_default=True)
    op.drop_column('employee_client_assignments', 'client_manager_email', mssql_drop_default=True)
    op.drop_column('employee_client_assignments', 'client_manager_name', mssql_drop_default=True)


def downgrade() -> None:
    """Downgrade schema - recreates the columns, blank (the original raw
    values are not recoverable from the normalized ClientManager table
    alone, since that table is keyed differently and dropping these
    columns forward is not expected to be reversed in practice; this
    downgrade exists so `alembic downgrade` never fails outright)."""
    op.add_column(
        'employee_client_assignments',
        sa.Column('client_manager_name', sa.String(length=256), nullable=False, server_default=''),
    )
    op.add_column(
        'employee_client_assignments',
        sa.Column('client_manager_email', sa.String(length=320), nullable=False, server_default=''),
    )
    op.add_column(
        'employee_client_assignments',
        sa.Column('client_manager_phone', sa.String(length=64), nullable=False, server_default=''),
    )
