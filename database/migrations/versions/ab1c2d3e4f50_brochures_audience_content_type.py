"""brochures: audience + resource_type + external_url (v2.26.0)

Extends client_documents to support:
- audience: 'client_specific' (default) or 'all_clients'
- resource_type: 'uploaded_file' (default) or 'external_link'
- external_url: HTTPS URL for external_link resources (nullable)

Storage-related columns (storage_object_name, original_filename, size_bytes,
sha256, content_type) are made nullable to accommodate external_link resources
that have no stored file. The unique constraint on storage_object_name is
preserved; NULLs are treated as distinct in both SQLite and Azure SQL, so
multiple external_link rows with NULL storage_object_name are safe.

client_id is made nullable so 'all_clients' resources can be created without
being tied to one specific client.

Existing rows are backfilled: audience='client_specific',
resource_type='uploaded_file'. No data loss.

Non-reversible downgrade raises RuntimeError.

Revision ID: ab1c2d3e4f50
Revises: z2a3b4c5d6e7
Create Date: 2026-12-02 00:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ab1c2d3e4f50"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "client_documents"


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name  # 'sqlite' or 'mssql'

    # --- Add new columns (guarded for idempotency on Azure SQL) ---
    if dialect == "mssql":
        bind.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.columns "
            "WHERE object_id=OBJECT_ID('client_documents') AND name='audience') "
            "ALTER TABLE client_documents ADD audience VARCHAR(32) NOT NULL DEFAULT 'client_specific'"
        ))
        bind.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.columns "
            "WHERE object_id=OBJECT_ID('client_documents') AND name='resource_type') "
            "ALTER TABLE client_documents ADD resource_type VARCHAR(32) NOT NULL DEFAULT 'uploaded_file'"
        ))
        bind.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.columns "
            "WHERE object_id=OBJECT_ID('client_documents') AND name='external_url') "
            "ALTER TABLE client_documents ADD external_url NVARCHAR(2048) NULL"
        ))
    else:
        # SQLite: batch_alter_table handles column additions
        with op.batch_alter_table(_TABLE) as batch_op:
            cols = {
                col["name"] for col in sa.inspect(bind).get_columns(_TABLE)
            }
            if "audience" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "audience",
                        sa.String(32),
                        nullable=False,
                        server_default="client_specific",
                    )
                )
            if "resource_type" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "resource_type",
                        sa.String(32),
                        nullable=False,
                        server_default="uploaded_file",
                    )
                )
            if "external_url" not in cols:
                batch_op.add_column(
                    sa.Column("external_url", sa.Unicode(2048), nullable=True)
                )

    # --- Make client_id and storage columns nullable (batch for SQLite compat) ---
    # On Azure SQL we use batch_alter_table too; it handles constraint drops/recreates.
    with op.batch_alter_table(
        _TABLE,
        recreate="always" if dialect == "sqlite" else "auto",
    ) as batch_op:
        # client_id: nullable for all_clients resources
        batch_op.alter_column("client_id", existing_type=sa.Uuid(), nullable=True)
        # Storage-related fields: nullable for external_link resources
        batch_op.alter_column(
            "storage_object_name", existing_type=sa.String(64), nullable=True
        )
        batch_op.alter_column(
            "original_filename", existing_type=sa.Unicode(255), nullable=True
        )
        batch_op.alter_column(
            "content_type", existing_type=sa.String(64), nullable=True
        )
        batch_op.alter_column("size_bytes", existing_type=sa.BigInteger(), nullable=True)
        batch_op.alter_column("sha256", existing_type=sa.String(64), nullable=True)

    # --- On SQLite, add new columns after batch_alter (batch recreates the table) ---
    if dialect == "sqlite":
        with op.batch_alter_table(_TABLE) as batch_op:
            cols = {
                col["name"] for col in sa.inspect(bind).get_columns(_TABLE)
            }
            if "audience" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "audience",
                        sa.String(32),
                        nullable=False,
                        server_default="client_specific",
                    )
                )
            if "resource_type" not in cols:
                batch_op.add_column(
                    sa.Column(
                        "resource_type",
                        sa.String(32),
                        nullable=False,
                        server_default="uploaded_file",
                    )
                )
            if "external_url" not in cols:
                batch_op.add_column(
                    sa.Column("external_url", sa.Unicode(2048), nullable=True)
                )

    # --- Backfill any rows that pre-date this migration ---
    bind.execute(
        sa.text(
            "UPDATE client_documents SET audience='client_specific' WHERE audience IS NULL"
        )
    )
    bind.execute(
        sa.text(
            "UPDATE client_documents SET resource_type='uploaded_file' WHERE resource_type IS NULL"
        )
    )


def downgrade() -> None:
    raise RuntimeError(
        "v2.26.0 Brochures audience/resource_type migration is not reversible. "
        "Restore from the pre-migration DB backup (az sql db copy)."
    )
