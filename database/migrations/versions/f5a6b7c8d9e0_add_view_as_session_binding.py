"""add view_as_sessions session binding (UAT Round 3 real View-As)

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-08-20 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f5a6b7c8d9e0'
down_revision: Union[str, Sequence[str], None] = 'e4f5a6b7c8d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('view_as_sessions', sa.Column('session_key_hash', sa.String(length=64), nullable=False, server_default=''))
    op.add_column(
        'view_as_sessions',
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text("'2000-01-01 00:00:00'")),
    )
    op.add_column('view_as_sessions', sa.Column('ended_reason', sa.String(length=16), nullable=False, server_default=''))
    op.create_index(op.f('ix_view_as_sessions_session_key_hash'), 'view_as_sessions', ['session_key_hash'], unique=False)

    # Any pre-existing session (from before real enforcement existed) had
    # no session key and can never be validly resumed by a client that
    # never received one - close them out explicitly rather than leaving
    # them looking "active" with an empty hash.
    view_as_sessions = sa.table(
        "view_as_sessions",
        sa.column("ended_at", sa.DateTime),
        sa.column("ended_reason", sa.String),
    )
    op.execute(
        view_as_sessions.update()
        .where(view_as_sessions.c.ended_at.is_(None))
        .values(ended_at=sa.text("CURRENT_TIMESTAMP"), ended_reason="migrated")
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_view_as_sessions_session_key_hash'), table_name='view_as_sessions')
    op.drop_column('view_as_sessions', 'ended_reason')
    op.drop_column('view_as_sessions', 'expires_at')
    op.drop_column('view_as_sessions', 'session_key_hash')
