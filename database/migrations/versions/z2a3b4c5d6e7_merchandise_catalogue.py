"""merchandise catalogue: products, variants, images, request artwork (2.20.0)

Additive and non-destructive:
- merchandise_products            Management-maintained Branded Merchandise
- merchandise_variants            requestable size/colour combinations
                                  (UNIQUE product/size/colour; "" = no option)
- merchandise_product_images      photo / size-guide metadata (bytes in Blob)
- merchandise_request_artworks    optional customer branding artwork metadata
- merchandise_requests            + product_id, variant_id (nullable FKs) and
                                  product_snapshot (nullable JSON). Existing
                                  rows - including historic "t_shirt" requests
                                  - keep NULL; nothing is backfilled or
                                  re-mapped.
- permissions                     merchandise_catalogue.view / .manage, both
                                  granted to portal_administrator.

Guarded: every table/column is created only when absent and permission rows
are re-inserted idempotently, so a re-run is a no-op. Downgrade REFUSES
(RuntimeError) while any product, artwork or catalogue-linked request exists;
otherwise it removes exactly what upgrade added.

Revision ID: z2a3b4c5d6e7
Revises: y1f2a3b4c5d6
Create Date: 2026-11-19 09:00:00.000000

"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "z2a3b4c5d6e7"
down_revision: str | Sequence[str] | None = "y1f2a3b4c5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REQUESTS = "merchandise_requests"
_PERMISSIONS = {
    "merchandise_catalogue.view": (
        "View the Branded Merchandise catalogue in Management, including drafts, and preview products "
        "as customers will see them."
    ),
    "merchandise_catalogue.manage": (
        "Create and edit Branded Merchandise products: photographs, size guides, sizes, colours, variants, "
        "measurements, availability, publication and archiving (Management → Merchandise Catalogue)."
    ),
}


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _has(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _request_columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_REQUESTS)}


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
    if not _has("merchandise_products"):
        op.create_table(
            "merchandise_products",
            sa.Column("id", sa.Uuid(), nullable=False),
            *_timestamps(),
            sa.Column("name", sa.Unicode(length=120), nullable=False),
            sa.Column("product_type", sa.Unicode(length=60), nullable=False),
            sa.Column("description", sa.Unicode(length=2000), nullable=True),
            sa.Column("sku", sa.Unicode(length=64), nullable=True),
            sa.Column("status", sa.String(length=16), nullable=False),
            sa.Column("is_available", sa.Boolean(), nullable=False),
            sa.Column("display_order", sa.Integer(), nullable=False),
            sa.Column("sizes", sa.JSON(), nullable=False),
            sa.Column("colours", sa.JSON(), nullable=False),
            sa.Column("measurement_fields", sa.JSON(), nullable=False),
            sa.Column("measurements", sa.JSON(), nullable=False),
            sa.Column("size_note", sa.Unicode(length=300), nullable=True),
            sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
            sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], name="fk_merch_products_created_by"),
            sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], name="fk_merch_products_updated_by"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_merchandise_products_status_order", "merchandise_products", ["status", "display_order"]
        )

    if not _has("merchandise_variants"):
        op.create_table(
            "merchandise_variants",
            sa.Column("id", sa.Uuid(), nullable=False),
            *_timestamps(),
            sa.Column("product_id", sa.Uuid(), nullable=False),
            sa.Column("size", sa.Unicode(length=40), nullable=False),
            sa.Column("colour", sa.Unicode(length=60), nullable=False),
            sa.Column("is_available", sa.Boolean(), nullable=False),
            sa.Column("sku", sa.Unicode(length=64), nullable=True),
            sa.Column("measurements", sa.JSON(), nullable=True),
            sa.Column("display_order", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["product_id"], ["merchandise_products.id"], name="fk_merch_variants_product"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("product_id", "size", "colour", name="uq_merchandise_variants_product_size_colour"),
        )
        op.create_index("ix_merchandise_variants_product_id", "merchandise_variants", ["product_id"])

    if not _has("merchandise_product_images"):
        op.create_table(
            "merchandise_product_images",
            sa.Column("id", sa.Uuid(), nullable=False),
            *_timestamps(),
            sa.Column("product_id", sa.Uuid(), nullable=False),
            sa.Column("kind", sa.String(length=16), nullable=False),
            sa.Column("storage_object_name", sa.String(length=64), nullable=False),
            sa.Column("content_type", sa.String(length=32), nullable=False),
            sa.Column("size_bytes", sa.BigInteger(), nullable=False),
            sa.Column("width", sa.Integer(), nullable=False),
            sa.Column("height", sa.Integer(), nullable=False),
            sa.Column("sha256", sa.String(length=64), nullable=False),
            sa.Column("alt_text", sa.Unicode(length=200), nullable=True),
            sa.Column("display_order", sa.Integer(), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["product_id"], ["merchandise_products.id"], name="fk_merch_images_product"),
            sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], name="fk_merch_images_uploaded_by"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("storage_object_name", name="uq_merchandise_product_images_object"),
        )
        op.create_index(
            "ix_merchandise_product_images_product_kind",
            "merchandise_product_images",
            ["product_id", "kind", "display_order"],
        )

    cols = _request_columns()
    if not {"product_id", "variant_id", "product_snapshot"} <= cols:
        with op.batch_alter_table(_REQUESTS) as batch:
            if "product_id" not in cols:
                batch.add_column(sa.Column("product_id", sa.Uuid(), nullable=True))
                batch.create_foreign_key(
                    "fk_merch_requests_product", "merchandise_products", ["product_id"], ["id"]
                )
            if "variant_id" not in cols:
                batch.add_column(sa.Column("variant_id", sa.Uuid(), nullable=True))
                batch.create_foreign_key(
                    "fk_merch_requests_variant", "merchandise_variants", ["variant_id"], ["id"]
                )
            if "product_snapshot" not in cols:
                batch.add_column(sa.Column("product_snapshot", sa.JSON(), nullable=True))
        indexes = {i["name"] for i in sa.inspect(bind).get_indexes(_REQUESTS)}
        if "ix_merchandise_requests_product_id" not in indexes:
            op.create_index("ix_merchandise_requests_product_id", _REQUESTS, ["product_id"])
        if "ix_merchandise_requests_variant_id" not in indexes:
            op.create_index("ix_merchandise_requests_variant_id", _REQUESTS, ["variant_id"])

    if not _has("merchandise_request_artworks"):
        op.create_table(
            "merchandise_request_artworks",
            sa.Column("id", sa.Uuid(), nullable=False),
            *_timestamps(),
            sa.Column("request_id", sa.Uuid(), nullable=True),
            sa.Column("client_id", sa.Uuid(), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=False),
            sa.Column("original_filename", sa.Unicode(length=255), nullable=False),
            sa.Column("storage_object_name", sa.String(length=64), nullable=False),
            sa.Column("content_type", sa.String(length=64), nullable=False),
            sa.Column("size_bytes", sa.BigInteger(), nullable=False),
            sa.Column("sha256", sa.String(length=64), nullable=False),
            sa.ForeignKeyConstraint(["request_id"], ["merchandise_requests.id"], name="fk_merch_artworks_request"),
            sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name="fk_merch_artworks_client"),
            sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"], name="fk_merch_artworks_uploaded_by"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("storage_object_name", name="uq_merchandise_request_artworks_object"),
        )
        op.create_index(
            "ix_merchandise_request_artworks_request", "merchandise_request_artworks", ["request_id"]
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
    blocking = 0
    for table in ("merchandise_products", "merchandise_request_artworks"):
        if _has(table):
            blocking += bind.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0
    if "product_id" in _request_columns():
        blocking += (
            bind.execute(sa.text(f"SELECT COUNT(*) FROM {_REQUESTS} WHERE product_id IS NOT NULL")).scalar() or 0
        )
    if blocking:
        raise RuntimeError(
            f"Refusing to downgrade: {blocking} catalogue product(s), artwork upload(s) or catalogue-linked "
            "request(s) exist. Export/remove them deliberately before dropping the catalogue schema."
        )
    _delete_existing_permissions()
    if _has("merchandise_request_artworks"):
        op.drop_index("ix_merchandise_request_artworks_request", table_name="merchandise_request_artworks")
        op.drop_table("merchandise_request_artworks")
    cols = _request_columns()
    indexes = {i["name"] for i in sa.inspect(bind).get_indexes(_REQUESTS)}
    for name in ("ix_merchandise_requests_variant_id", "ix_merchandise_requests_product_id"):
        if name in indexes:
            op.drop_index(name, table_name=_REQUESTS)
    if cols & {"product_id", "variant_id", "product_snapshot"}:
        with op.batch_alter_table(_REQUESTS) as batch:
            if "product_snapshot" in cols:
                batch.drop_column("product_snapshot")
            if "variant_id" in cols:
                batch.drop_constraint("fk_merch_requests_variant", type_="foreignkey")
                batch.drop_column("variant_id")
            if "product_id" in cols:
                batch.drop_constraint("fk_merch_requests_product", type_="foreignkey")
                batch.drop_column("product_id")
    for table, indexes_to_drop in (
        ("merchandise_product_images", ("ix_merchandise_product_images_product_kind",)),
        ("merchandise_variants", ("ix_merchandise_variants_product_id",)),
        ("merchandise_products", ("ix_merchandise_products_status_order",)),
    ):
        if _has(table):
            for index in indexes_to_drop:
                op.drop_index(index, table_name=table)
            op.drop_table(table)
