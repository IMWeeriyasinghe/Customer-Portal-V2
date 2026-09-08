"""add user_sessions (application-session lifecycle log)

One new table, additive, no backfill. One row per application session (not
per request). Establishment / touch / lazy idle-close all happen in
app/api/deps.py, best-effort and fully wrapped - a session-write failure
never breaks an authenticated request. Gated by SESSION_AUDIT_ENABLED
(default true). ``downgrade`` drops the table.

Never stores a token / secret / raw IP / full user-agent - only a one-way
salted hash of (user-agent + IP prefix).

Revision ID: f7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-09-08 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_reason", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("environment", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("auth_method", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("entra_session_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("client_fingerprint", sa.String(length=64), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_index(
        "ix_user_sessions_user_id_started_at", "user_sessions", ["user_id", "started_at"], unique=False
    )
    op.create_index(
        "ix_user_sessions_entra_session_id", "user_sessions", ["entra_session_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_user_sessions_entra_session_id", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_id_started_at", table_name="user_sessions")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
    op.drop_table("user_sessions")
