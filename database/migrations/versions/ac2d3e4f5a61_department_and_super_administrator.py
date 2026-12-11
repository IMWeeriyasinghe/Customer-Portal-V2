"""employees.department + Portal Super Administrator role (v2.28.0, CP-02/CP-03)

- employees.department: nullable String(256). NULL = not yet synced (treated
  fail-closed by app/services/employee_eligibility.py). Populated by the next
  live BambooHR sync - no backfill here (a migration cannot call BambooHR).
- permissions: employees.back_of_house.view, leave.approve, leave.approve_all
  (Super-Administrator-only; NOT granted to portal_administrator).
- role: portal_super_administrator = every permission in the catalogue.
- grants portal_super_administrator to the protected system owner (matched
  by normalized email, the same identity used by app/core/protected_admin.py)
  when that user row exists.

Guarded and idempotent. Downgrade removes exactly what upgrade added
(the column only when it holds no data, else RuntimeError).

Revision ID: ac2d3e4f5a61
Revises: ab1c2d3e4f50
Create Date: 2026-12-10 00:00:00.000000
"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "ac2d3e4f5a61"
down_revision: str | Sequence[str] | None = "ab1c2d3e4f50"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLE_KEY = "portal_super_administrator"
_OWNER_EMAIL = "madushanka.weeriyasinghe@dijitalteam.com"
_PERMISSIONS = {
    "employees.back_of_house.view": (
        'View Back of House team members (BambooHR Department "Dijital Team"). Portal Super Administrator only.'
    ),
    "leave.approve": (
        "Approve or reject Front of House team member leave requests within the user's own "
        "client/team scope (Team Member Leave Approval)."
    ),
    "leave.approve_all": (
        "Approve or reject leave for every eligible Front of House team member across all clients. "
        "Portal Super Administrator only."
    ),
}

_roles = sa.table(
    "roles",
    sa.column("id", sa.Uuid()),
    sa.column("key", sa.String()),
    sa.column("display_name", sa.String()),
    sa.column("description", sa.String()),
    sa.column("is_system", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
_permissions = sa.table(
    "permissions",
    sa.column("id", sa.Uuid()),
    sa.column("key", sa.String()),
    sa.column("description", sa.String()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
_role_permissions = sa.table(
    "role_permissions",
    sa.column("role_id", sa.Uuid()),
    sa.column("permission_id", sa.Uuid()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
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


def _uuid(v):
    return v if isinstance(v, uuid.UUID) else uuid.UUID(str(v))


def _employee_columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("employees")}


def upgrade() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)

    if "department" not in _employee_columns():
        with op.batch_alter_table("employees") as batch:
            batch.add_column(sa.Column("department", sa.String(256), nullable=True))

    existing = {r[0] for r in bind.execute(sa.select(_permissions.c.key))}
    to_add = {k: d for k, d in _PERMISSIONS.items() if k not in existing}
    if to_add:
        op.bulk_insert(
            _permissions,
            [{"id": uuid.uuid4(), "key": k, "description": d, "created_at": now, "updated_at": now}
             for k, d in to_add.items()],
        )

    role_id = bind.execute(sa.select(_roles.c.id).where(_roles.c.key == _ROLE_KEY)).scalar()
    if role_id is None:
        role_id = uuid.uuid4()
        op.bulk_insert(_roles, [{
            "id": role_id, "key": _ROLE_KEY, "display_name": "Portal Super Administrator",
            "description": (
                "Every Portal Administrator capability plus Back of House team member visibility and "
                "global Team Member Leave Approval for all Front of House team members. Reserved for "
                "the protected system owner."
            ),
            "is_system": True, "created_at": now, "updated_at": now,
        }])
    role_id = _uuid(role_id)

    # Super Administrator holds every permission in the catalogue.
    have = {_uuid(r[0]) for r in bind.execute(
        sa.select(_role_permissions.c.permission_id).where(_role_permissions.c.role_id == role_id))}
    all_perm_ids = [_uuid(r[0]) for r in bind.execute(sa.select(_permissions.c.id))]
    missing = [pid for pid in all_perm_ids if pid not in have]
    if missing:
        op.bulk_insert(_role_permissions, [
            {"role_id": role_id, "permission_id": pid, "created_at": now, "updated_at": now} for pid in missing
        ])

    owner_id = bind.execute(
        sa.text("SELECT id FROM users WHERE email_normalized = :e").bindparams(e=_OWNER_EMAIL)
    ).scalar()
    if owner_id is not None:
        owner_id = _uuid(owner_id)
        granted = bind.execute(sa.select(_user_roles.c.id).where(
            _user_roles.c.user_id == owner_id, _user_roles.c.role_id == role_id)).scalar()
        if granted is None:
            op.bulk_insert(_user_roles, [{
                "id": uuid.uuid4(), "created_at": now, "updated_at": now, "user_id": owner_id,
                "role_id": role_id, "granted_at": now, "revoked_at": None,
            }])


def downgrade() -> None:
    bind = op.get_bind()
    if "department" in _employee_columns():
        populated = bind.execute(
            sa.text("SELECT COUNT(*) FROM employees WHERE department IS NOT NULL")).scalar() or 0
        if populated:
            raise RuntimeError(
                f"Refusing to downgrade: employees.department holds {populated} synced value(s). "
                "Disable BACK_OF_HOUSE_EXCLUSION_ENABLED instead; dropping the column loses CP-02 data."
            )
    role_id = bind.execute(sa.select(_roles.c.id).where(_roles.c.key == _ROLE_KEY)).scalar()
    if role_id is not None:
        role_id = _uuid(role_id)
        bind.execute(_user_roles.delete().where(_user_roles.c.role_id == role_id))
        bind.execute(_role_permissions.delete().where(_role_permissions.c.role_id == role_id))
        bind.execute(_roles.delete().where(_roles.c.id == role_id))
    for key in _PERMISSIONS:
        bind.execute(sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE [key] = :k)"
        ).bindparams(k=key))
        bind.execute(sa.text("DELETE FROM user_permission_grants WHERE permission_key = :k").bindparams(k=key))
        bind.execute(sa.text("DELETE FROM permissions WHERE [key] = :k").bindparams(k=key))
    if "department" in _employee_columns():
        with op.batch_alter_table("employees") as batch:
            batch.drop_column("department")
