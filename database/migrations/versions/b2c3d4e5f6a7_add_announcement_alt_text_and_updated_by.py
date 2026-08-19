"""add announcement alt_text and updated_by_user_id

Revision ID: b2c3d4e5f6a7
Revises: a1f2c3d4e5b6
Create Date: 2026-08-19 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, Sequence[str], None] = 'a1f2c3d4e5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('portal_announcements', sa.Column('alt_text', sa.String(length=256), nullable=False, server_default=''))
    # No FK constraint added here (SQLite can't ALTER-add a constraint
    # without a batch/copy-table rebuild); the ORM model still declares
    # the relationship for application-level integrity, matching this
    # table's own created_by_user_id column, which is only FK-enforced
    # because it was present in the original CREATE TABLE.
    op.add_column('portal_announcements', sa.Column('updated_by_user_id', sa.Uuid(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('portal_announcements', 'updated_by_user_id')
    op.drop_column('portal_announcements', 'alt_text')
