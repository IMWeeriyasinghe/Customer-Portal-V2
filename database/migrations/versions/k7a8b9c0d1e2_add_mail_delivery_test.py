"""add mail_delivery_tests + seed portal_invitations.test_delivery (2.3.1)

Additive, no backfill. `mail_delivery_tests` is the audit/rate-limit log for
the new Portal Administrator "Delivery Test" diagnostic - entirely separate
from `portal_invitations`; a row here never represents portal access.

Also seeds the `portal_invitations.test_delivery` permission and grants it
to `portal_administrator` (mirrors the seed pattern in
`h3c4d5e6f7a8_add_portal_invitations_permission`). Idempotent: any
pre-existing row for this key (and its edges) is removed first, then
re-inserted. `downgrade` drops the table and removes the permission.

Revision ID: k7a8b9c0d1e2
Revises: j6f7a8b9c0d1
Create Date: 2026-09-22 00:00:00.000000

"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "k7a8b9c0d1e2"
down_revision: Union[str, Sequence[str], None] = "j6f7a8b9c0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_KEY = "portal_invitations.test_delivery"
_DESC = (
    "Send a fixed, non-invitation diagnostic email to any address to verify the mail channel is "
    "working, without creating portal access, an Entra guest, or a portal invitation."
)


def _delete_existing_permission() -> None:
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE [key] = :k)"
        ).bindparams(k=_KEY)
    )
    op.execute(sa.text("DELETE FROM permissions WHERE [key] = :k").bindparams(k=_KEY))


def upgrade() -> None:
    op.create_table(
        "mail_delivery_tests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_normalized", sa.String(length=320), nullable=False),
        sa.Column("recipient_scope", sa.String(length=16), nullable=False),
        sa.Column("environment", sa.String(length=32), nullable=False),
        sa.Column("policy", sa.String(length=32), nullable=False),
        sa.Column("transport", sa.String(length=16), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=False),
        sa.Column("failure_reason", sa.Unicode(length=500), nullable=False, server_default=""),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_mail_delivery_tests_requested_by_user_id",
        "mail_delivery_tests",
        ["requested_by_user_id"],
    )
    op.create_index(
        "ix_mail_delivery_tests_correlation_id",
        "mail_delivery_tests",
        ["correlation_id"],
    )
    op.create_index(
        "ix_mail_delivery_tests_requested_by_created_at",
        "mail_delivery_tests",
        ["requested_by_user_id", "created_at"],
    )

    _delete_existing_permission()
    now = datetime.now(UTC)
    perm_id = uuid.uuid4()
    op.bulk_insert(
        sa.table(
            "permissions",
            sa.column("id", sa.Uuid()),
            sa.column("key", sa.String()),
            sa.column("description", sa.String()),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
        ),
        [{"id": perm_id, "key": _KEY, "description": _DESC, "created_at": now, "updated_at": now}],
    )
    admin_role_id = op.get_bind().execute(
        sa.text("SELECT id FROM roles WHERE [key] = 'portal_administrator'")
    ).scalar()
    if admin_role_id is not None:
        op.bulk_insert(
            sa.table(
                "role_permissions",
                sa.column("role_id", sa.Uuid()),
                sa.column("permission_id", sa.Uuid()),
                sa.column("created_at", sa.DateTime(timezone=True)),
                sa.column("updated_at", sa.DateTime(timezone=True)),
            ),
            [
                {
                    "role_id": admin_role_id if isinstance(admin_role_id, uuid.UUID) else uuid.UUID(str(admin_role_id)),
                    "permission_id": perm_id,
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )


def downgrade() -> None:
    _delete_existing_permission()
    op.drop_index("ix_mail_delivery_tests_requested_by_created_at", table_name="mail_delivery_tests")
    op.drop_index("ix_mail_delivery_tests_correlation_id", table_name="mail_delivery_tests")
    op.drop_index("ix_mail_delivery_tests_requested_by_user_id", table_name="mail_delivery_tests")
    op.drop_table("mail_delivery_tests")
