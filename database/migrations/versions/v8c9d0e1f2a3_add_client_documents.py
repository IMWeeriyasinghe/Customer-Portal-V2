"""add client_documents + seed client_documents.view/.manage (2.16.0)

Additive, no backfill. `client_documents` holds metadata for Client Services
brochures/documents; the files themselves live in the separate private
client-documents store (never in SQL).

Seeds two permissions and grants both to `portal_administrator` (mirrors
`k7a8b9c0d1e2_add_mail_delivery_test`):
- client_documents.view   - a baseline capability (held implicitly by every
  active user in code); access to any client's documents is still decided
  per request from the user's own active client relationships.
- client_documents.manage - Management: upload/rename/replace/remove.

Guarded: the table is only created when absent, and any pre-existing rows for
the two keys (and their role edges) are removed before re-insertion, so a
re-run is idempotent.

Downgrade removes the permission rows and drops the table, but REFUSES
(RuntimeError) while any client_documents row exists - document metadata is
never silently destroyed.

Revision ID: v8c9d0e1f2a3
Revises: u7b8c9d0e1f2
Create Date: 2026-11-18 00:00:00.000000

"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "v8c9d0e1f2a3"
down_revision: str | Sequence[str] | None = "u7b8c9d0e1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "client_documents"
_PERMISSIONS = {
    "client_documents.view": (
        "View and download Client Services brochures and documents for clients the user has an "
        "active Client User, Client Manager or Diji CS relationship with."
    ),
    "client_documents.manage": (
        "Upload, rename, replace and remove client brochures and documents (Management → Client Documents)."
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
            sa.Column("client_id", sa.Uuid(), nullable=False),
            sa.Column("title", sa.Unicode(length=200), nullable=False),
            sa.Column("description", sa.Unicode(length=1000), nullable=True),
            sa.Column("original_filename", sa.Unicode(length=255), nullable=False),
            sa.Column("storage_object_name", sa.String(length=64), nullable=False),
            sa.Column("content_type", sa.String(length=64), nullable=False),
            sa.Column("size_bytes", sa.BigInteger(), nullable=False),
            sa.Column("sha256", sa.String(length=64), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=False),
            sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("file_replaced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("deleted_by_user_id", sa.Uuid(), nullable=True),
            sa.ForeignKeyConstraint(["client_id"], ["clients.id"]),
            sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"]),
            sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"]),
            sa.ForeignKeyConstraint(["deleted_by_user_id"], ["users.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("storage_object_name", name="uq_client_documents_storage_object_name"),
        )
        op.create_index(
            "ix_client_documents_client_id_deleted_at", _TABLE, ["client_id", "deleted_at"]
        )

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
                "Export/remove client documents deliberately before dropping the table."
            )
    _delete_existing_permissions()
    if sa.inspect(bind).has_table(_TABLE):
        op.drop_index("ix_client_documents_client_id_deleted_at", table_name=_TABLE)
        op.drop_table(_TABLE)
