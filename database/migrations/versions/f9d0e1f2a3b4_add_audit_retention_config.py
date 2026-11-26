"""add audit_retention_config (Phase 7 - policy + hot-path only)

One new singleton table. Holds the *hot* (searchable-in-portal) window per
audit class plus an archive toggle/destination for the LATER archival phase.
No archive or purge job runs against this row yet (docs/operations/AUDIT_RETENTION.md),
and this system never performs a physical audit-row delete in this phase.

Additive; no data step (the row is created lazily by
app/services/audit_retention.py::get_or_create_retention_config with the
approved default windows). ``downgrade`` drops the table.

Revision ID: f9d0e1f2a3b4
Revises: f8c9d0e1f2a3
Create Date: 2026-09-08 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f9d0e1f2a3b4"
down_revision: Union[str, Sequence[str], None] = "f8c9d0e1f2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_retention_config",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("auth_hot_days", sa.Integer(), nullable=False, server_default="365"),
        sa.Column("admin_hot_days", sa.Integer(), nullable=False, server_default="365"),
        sa.Column("operational_hot_days", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("cold_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("archive_destination", sa.String(length=256), nullable=False, server_default=""),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("audit_retention_config")
