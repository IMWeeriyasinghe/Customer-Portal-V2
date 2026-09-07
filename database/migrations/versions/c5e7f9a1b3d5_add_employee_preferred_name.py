"""add employee preferred_name

Additive, backward-compatible: one new NOT NULL VARCHAR(128) column,
default ''. Mirrors first_name / last_name. No data rewrite - existing
rows get ''. downgrade drops the column.

BambooHR "Preferred Name" (GET /employees/directory -> preferredName).
Populated on the next live sync (app/integrations/bamboo/source.py);
consumed only through app/services/display_name.py::resolve_display_name.
Never used for identity, lookup, matching, dedup, or authorization.

Revision ID: c5e7f9a1b3d5
Revises: b1c2d3e4f5a6
Create Date: 2026-09-06 04:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c5e7f9a1b3d5"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "employees",
        sa.Column("preferred_name", sa.String(length=128), nullable=False, server_default=""),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("employees", "preferred_name")
