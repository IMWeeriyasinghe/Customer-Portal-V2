"""add employees.employment_lifecycle_state (Task 4 - confirmed future starters)

Revision ID: f1a2b3c4d5e6
Revises: 2c5cc1d1d955
Create Date: 2026-08-21 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1a2b3c4d5e6'
down_revision: Union[str, Sequence[str], None] = '2c5cc1d1d955'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'employees',
        sa.Column('employment_lifecycle_state', sa.String(length=32), nullable=False, server_default='ACTIVE'),
    )
    # Every existing row was persisted under the active-employees-only
    # rule (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md) - every row that
    # exists at all today is therefore a genuine, confirmed-Active
    # employee, never a future starter (that eligibility path did not
    # exist before this migration). The column server_default already
    # covers this for a fresh insert; this UPDATE makes it an explicit,
    # auditable fact for every row that predates the migration too,
    # rather than relying on the default alone.
    employees = sa.table(
        "employees",
        sa.column("id", sa.String),
        sa.column("employment_lifecycle_state", sa.String),
    )
    conn = op.get_bind()
    conn.execute(employees.update().values(employment_lifecycle_state="ACTIVE"))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('employees', 'employment_lifecycle_state')
