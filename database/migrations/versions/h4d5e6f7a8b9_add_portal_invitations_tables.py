"""add portal_invitations + entra_directory (2.3.0 Portal Invitations)

Two new tables, additive, no backfill:

  * portal_invitations - one live record per normalised email (unique).
    Tracks the full status lifecycle; graph_message_id is NOT proof of
    delivery.
  * entra_directory - a synced slice of the Entra directory used to match
    a recipient to an immutable Object ID + tenant (validated-email match
    is an onboarding fallback only).

``downgrade`` drops both tables.

Revision ID: h4d5e6f7a8b9
Revises: h3c4d5e6f7a8
Create Date: 2026-09-09 07:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h4d5e6f7a8b9"
down_revision: Union[str, Sequence[str], None] = "h3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "portal_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("email_normalized", sa.String(length=320), nullable=False),
        sa.Column("target_user_id", sa.Uuid(), nullable=True),
        sa.Column("entra_object_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("entra_tenant_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("match_confidence", sa.String(length=8), nullable=False, server_default="none"),
        sa.Column("intended_context", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="not_sent"),
        sa.Column("welcome_state", sa.String(length=16), nullable=False, server_default="not_submitted"),
        sa.Column("first_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("cohort", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("sent_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("send_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("graph_message_id", sa.String(length=256), nullable=False, server_default=""),
        sa.Column("last_error", sa.String(length=1024), nullable=False, server_default=""),
        sa.Column("b2b_invitation_id", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("b2b_redeem_url", sa.String(length=1024), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["sent_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_portal_invitations_email_normalized",
        "portal_invitations",
        ["email_normalized"],
        unique=True,
    )
    op.create_index("ix_portal_invitations_status", "portal_invitations", ["status"], unique=False)
    op.create_index("ix_portal_invitations_cohort", "portal_invitations", ["cohort"], unique=False)

    op.create_table(
        "entra_directory",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("entra_object_id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("upn", sa.String(length=320), nullable=False, server_default=""),
        sa.Column("mail", sa.String(length=320), nullable=False, server_default=""),
        sa.Column("other_mails", sa.Text(), nullable=False, server_default=""),
        sa.Column("user_type", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("external_state", sa.String(length=24), nullable=False, server_default=""),
        sa.Column("creation_type", sa.String(length=32), nullable=False, server_default=""),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_entra_directory_entra_object_id", "entra_directory", ["entra_object_id"], unique=True
    )
    op.create_index("ix_entra_directory_upn", "entra_directory", ["upn"], unique=False)
    op.create_index("ix_entra_directory_mail", "entra_directory", ["mail"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_entra_directory_mail", table_name="entra_directory")
    op.drop_index("ix_entra_directory_upn", table_name="entra_directory")
    op.drop_index("ix_entra_directory_entra_object_id", table_name="entra_directory")
    op.drop_table("entra_directory")
    op.drop_index("ix_portal_invitations_cohort", table_name="portal_invitations")
    op.drop_index("ix_portal_invitations_status", table_name="portal_invitations")
    op.drop_index("ix_portal_invitations_email_normalized", table_name="portal_invitations")
    op.drop_table("portal_invitations")
