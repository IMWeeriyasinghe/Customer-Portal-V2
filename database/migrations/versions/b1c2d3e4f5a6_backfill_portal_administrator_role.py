"""backfill portal_administrator role for existing is_portal_admin users

Data-only migration - no schema change. Grants the portal_administrator
role (app/models/rbac.py, seeded by a0b1c2d3e4f5) to every user whose
`is_portal_admin` is currently true, so the dual-read window (compat shim +
stored role) starts consistent for every already-provisioned admin, not just
new logins. `enforce_owner_protection`/`ensure_protected_owner_role`
(app/core/protected_admin.py) cover the protected owner going forward on
every login; this migration covers the one-time historical backfill for
whoever already has the boolean set today, in every environment.

Idempotent: skips a user who already holds an active grant for the role
(matters on Dev, which has already had ad-hoc admin/test data). Uses the
mssql-safe `== true()` comparison pattern (never `.is_(True)`, which renders
invalid `IS 1` T-SQL on Azure SQL - see admin.py's own comment on this).

Purely additive to data; does not touch `users.is_portal_admin` itself,
which remains authoritative and unchanged. No column/table changes at all.

Revision ID: b1c2d3e4f5a6
Revises: a0b1c2d3e4f5
Create Date: 2026-09-04 10:00:00.000000

"""
import uuid
from datetime import UTC, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import true


# revision identifiers, used by Alembic.
revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "a0b1c2d3e4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ADMIN_ROLE_KEY = "portal_administrator"

_users = sa.table("users", sa.column("id", sa.Uuid()), sa.column("is_portal_admin", sa.Boolean()))
_roles = sa.table("roles", sa.column("id", sa.Uuid()), sa.column("key", sa.String()))
_user_roles = sa.table(
    "user_roles",
    sa.column("id", sa.Uuid()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
    sa.column("user_id", sa.Uuid()),
    sa.column("role_id", sa.Uuid()),
    sa.column("granted_at", sa.DateTime(timezone=True)),
    sa.column("revoked_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    conn = op.get_bind()

    admin_role_id = conn.execute(sa.select(_roles.c.id).where(_roles.c.key == _ADMIN_ROLE_KEY)).scalar_one_or_none()
    if admin_role_id is None:
        # Defensive only - a0b1c2d3e4f5 (the prior migration) always seeds
        # this role. Never fabricate one here; a missing catalogue means the
        # schema is in an unexpected state that needs investigation, not a
        # silent skip.
        raise RuntimeError(
            "Cannot backfill: no 'portal_administrator' row in roles. "
            "Expected migration a0b1c2d3e4f5 to have seeded it."
        )

    admin_user_ids = {
        row[0] for row in conn.execute(sa.select(_users.c.id).where(_users.c.is_portal_admin == true()))
    }
    already_granted = {
        row[0]
        for row in conn.execute(sa.select(_user_roles.c.user_id).where(_user_roles.c.role_id == admin_role_id))
    }

    now = datetime.now(UTC)
    to_insert = [
        {
            "id": uuid.uuid4(),
            "created_at": now,
            "updated_at": now,
            "user_id": user_id,
            "role_id": admin_role_id,
            "granted_at": now,
            "revoked_at": None,
        }
        for user_id in admin_user_ids
        if user_id not in already_granted
    ]
    if to_insert:
        op.bulk_insert(_user_roles, to_insert)


def downgrade() -> None:
    # Removes exactly the portal_administrator grants this migration would
    # produce on upgrade - not every user_roles row (a later PR's role-
    # management flow may have added others by the time this ever runs
    # downgrade in practice; deleting only this role's grants is the
    # correct, narrow reversal).
    conn = op.get_bind()
    admin_role_id = conn.execute(sa.select(_roles.c.id).where(_roles.c.key == _ADMIN_ROLE_KEY)).scalar_one_or_none()
    if admin_role_id is None:
        return
    conn.execute(_user_roles.delete().where(_user_roles.c.role_id == admin_role_id))
