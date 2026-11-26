"""add merchandise_requests + seed merchandise_requests.submit/.view (2.17.0)

Additive, no backfill. One row per standard-merchandise request; the UNIQUE
idempotency_key is the database-level duplicate guard (one form instance can
never produce two rows, and so never two HubSpot tickets).

Seeds two permissions and grants both to `portal_administrator`:
- merchandise_requests.submit - baseline capability (held implicitly by every
  active user in code); who may submit for which client is decided per request
  from the actor's own active Client User / Client Manager relationships.
- merchandise_requests.view   - Management: request log + reconciliation.

Guarded (table created only when absent; permission rows re-inserted
idempotently). Downgrade REFUSES (RuntimeError) while any request row exists.

Revision ID: w9d0e1f2a3b4
Revises: v8c9d0e1f2a3
Create Date: 2026-11-18 00:00:00.000000

"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "w9d0e1f2a3b4"
down_revision: str | Sequence[str] | None = "v8c9d0e1f2a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "merchandise_requests"
_PERMISSIONS = {
    "merchandise_requests.submit": (
        "Request standard merchandise for a client the user has an active Client User or Client Manager "
        "relationship with (creates a HubSpot ticket for Dijital Team)."
    ),
    "merchandise_requests.view": (
        "View the merchandise request log and reconcile requests whose HubSpot ticket could not be confirmed."
    ),
}


def _delete_existing_permissions() -> None:
    for key in _PERMISSIONS:
        op.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_id IN "
                "(SELECT id FROM permissions WHERE [key] = :k)"
            ).bindparams(k=key)
        )
        op.execute(sa.text("DELETE FROM user_permission_grants WHERE permission_key = :k").bindparams(k=key))
        op.execute(sa.text("DELETE FROM permissions WHERE [key] = :k").bindparams(k=key))


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(_TABLE):
        op.create_table(
            _TABLE,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("idempotency_key", sa.Uuid(), nullable=False),
            sa.Column("client_id", sa.Uuid(), nullable=False),
            sa.Column("requester_user_id", sa.Uuid(), nullable=False),
            sa.Column("requester_name", sa.Unicode(length=256), nullable=False),
            sa.Column("requester_email", sa.String(length=320), nullable=False),
            sa.Column("item_key", sa.String(length=64), nullable=False),
            sa.Column("comment", sa.Unicode(length=500), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("hubspot_ticket_id", sa.String(length=64), nullable=True),
            sa.Column("attempt_count", sa.Integer(), nullable=False),
            sa.Column("last_error_code", sa.String(length=64), nullable=True),
            sa.Column("last_error", sa.Unicode(length=500), nullable=True),
            sa.Column("environment", sa.String(length=32), nullable=False),
            sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["client_id"], ["clients.id"]),
            sa.ForeignKeyConstraint(["requester_user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("idempotency_key", name="uq_merchandise_requests_idempotency_key"),
        )
        op.create_index(
            "ix_merchandise_requests_requester_created", _TABLE, ["requester_user_id", "created_at"]
        )
        op.create_index("ix_merchandise_requests_status", _TABLE, ["status"])

    _delete_existing_permissions()
    now = datetime.now(UTC)
    perm_ids = {key: uuid.uuid4() for key in _PERMISSIONS}
    op.bulk_insert(
        sa.table(
            "permissions",
            sa.column("id", sa.Uuid()),
            sa.column("key", sa.String()),
            sa.column("description", sa.String()),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
        ),
        [
            {"id": perm_ids[k], "key": k, "description": d, "created_at": now, "updated_at": now}
            for k, d in _PERMISSIONS.items()
        ],
    )
    admin_role_id = bind.execute(sa.text("SELECT id FROM roles WHERE [key] = 'portal_administrator'")).scalar()
    if admin_role_id is not None:
        role_id = admin_role_id if isinstance(admin_role_id, uuid.UUID) else uuid.UUID(str(admin_role_id))
        op.bulk_insert(
            sa.table(
                "role_permissions",
                sa.column("role_id", sa.Uuid()),
                sa.column("permission_id", sa.Uuid()),
                sa.column("created_at", sa.DateTime(timezone=True)),
                sa.column("updated_at", sa.DateTime(timezone=True)),
            ),
            [
                {"role_id": role_id, "permission_id": pid, "created_at": now, "updated_at": now}
                for pid in perm_ids.values()
            ],
        )


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table(_TABLE):
        remaining = bind.execute(sa.text(f"SELECT COUNT(*) FROM {_TABLE}")).scalar() or 0
        if remaining:
            raise RuntimeError(
                f"Refusing to downgrade: {_TABLE} still holds {remaining} row(s). "
                "Export/remove merchandise requests deliberately before dropping the table."
            )
    _delete_existing_permissions()
    if sa.inspect(bind).has_table(_TABLE):
        op.drop_index("ix_merchandise_requests_status", table_name=_TABLE)
        op.drop_index("ix_merchandise_requests_requester_created", table_name=_TABLE)
        op.drop_table(_TABLE)
