"""add announcement attachment columns

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-08-19 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('portal_announcements', sa.Column('attachment_url', sa.String(length=1024), nullable=False, server_default=''))
    op.add_column('portal_announcements', sa.Column('attachment_name', sa.String(length=256), nullable=False, server_default=''))
    op.add_column('portal_announcements', sa.Column('attachment_mime', sa.String(length=64), nullable=False, server_default=''))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('portal_announcements', 'attachment_mime')
    op.drop_column('portal_announcements', 'attachment_name')
    op.drop_column('portal_announcements', 'attachment_url')
