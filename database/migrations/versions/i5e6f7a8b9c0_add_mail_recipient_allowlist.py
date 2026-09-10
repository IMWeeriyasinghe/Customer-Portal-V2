"""add mail_recipient_allowlist (portal-managed invitation recipient allowlist)

Additive, no backfill. One row per normalised (trimmed + lower-cased) email
address that a Portal Administrator has approved to receive an invitation, in
addition to the environment-configured MAIL_ALLOWLIST. Exact addresses only -
no wildcard / whole-domain rows. ``enabled`` is the on/off switch; disabling
or deleting a row never revokes an already-sent invitation.

``downgrade`` drops the table.

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
Create Date: 2026-09-11 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "i5e6f7a8b9c0"
down_revision: Union[str, Sequence[str], None] = "h4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mail_recipient_allowlist",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("normalized_email", sa.String(length=320), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("note", sa.Unicode(length=500), nullable=False, server_default=""),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_mail_recipient_allowlist_normalized_email",
        "mail_recipient_allowlist",
        ["normalized_email"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_mail_recipient_allowlist_normalized_email",
        table_name="mail_recipient_allowlist",
    )
    op.drop_table("mail_recipient_allowlist")
