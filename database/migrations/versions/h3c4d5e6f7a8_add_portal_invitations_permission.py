"""seed the portal_invitations.manage permission (2.3.0 Portal Invitations)

Inserts the ``portal_invitations.manage`` row into ``permissions`` and a
``role_permissions`` edge to ``portal_administrator`` (mirrors the seed in
``a0b1c2d3e4f5`` / ``app/repositories/rbac.py``). Data-only; no schema
change. Idempotent: any pre-existing row for this key (and its edges) is
removed first, then re-inserted. ``downgrade`` removes them.

Revision ID: h3c4d5e6f7a8
Revises: h2b3c4d5e6f7
Create Date: 2026-09-09 07:00:00.000000

"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h3c4d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "h2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_KEY = "portal_invitations.manage"
_DESC = (
    "Invite people to the portal and track rollout: select recipients, send single or controlled "
    "bulk invitations, preview the branded message, and see sent / failed / logged-in status."
)


def _delete_existing() -> None:
    # "key" is a reserved word in T-SQL - bracket-quote it (SQLite accepts
    # the same [ ] quoting, so this stays dialect-portable).
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN "
            "(SELECT id FROM permissions WHERE [key] = :k)"
        ).bindparams(k=_KEY)
    )
    op.execute(sa.text("DELETE FROM permissions WHERE [key] = :k").bindparams(k=_KEY))


def upgrade() -> None:
    _delete_existing()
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
    _delete_existing()
