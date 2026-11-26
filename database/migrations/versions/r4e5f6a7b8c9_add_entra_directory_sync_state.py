"""add entra_directory_sync_state (2.13.0 Entra directory match)

One new table, additive, no backfill:

  * entra_directory_sync_state - a single-row status record (id="singleton",
    same convention as sync_locks) letting the Entra-match logic
    distinguish "this directory has never been successfully synced" from
    "it was synced and this person genuinely isn't in it", and survive a
    failed Graph sync without losing the last-known-good counts.

Seeds the one singleton row so app code never has to lazily create it on
first read (sync_locks' own migration does the same for its row).

``downgrade`` drops the table.

Revision ID: r4e5f6a7b8c9
Revises: q3a4b5c6d7e8
Create Date: 2026-10-12 09:00:00.000000

"""
from datetime import UTC, datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "r4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "q3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "entra_directory_sync_state",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=1024), nullable=False, server_default=""),
        sa.Column("users_retrieved", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("removed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id"),
    )
    # A plain op.execute() INSERT, not op.bulk_insert() - bulk_insert's MSSQL
    # offline-SQL (--sql) generation wraps every bulk_insert in
    # SET IDENTITY_INSERT ON/OFF unconditionally, which Azure SQL rejects
    # outright for a table with no identity column ("Table ... does not
    # have the identity property"), aborting the whole transaction -
    # confirmed live against a rehearsal copy of the Dev database before
    # this fix. id is an ordinary VARCHAR primary key (same as sync_locks),
    # never an identity column, so this table must never be wrapped that way.
    now = datetime.now(UTC)
    entra_directory_sync_state = sa.table(
        "entra_directory_sync_state",
        sa.column("id", sa.String(length=16)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("last_attempted_at", sa.DateTime(timezone=True)),
        sa.column("last_success_at", sa.DateTime(timezone=True)),
        sa.column("last_error", sa.String(length=1024)),
        sa.column("users_retrieved", sa.Integer()),
        sa.column("created_count", sa.Integer()),
        sa.column("updated_count", sa.Integer()),
        sa.column("removed_count", sa.Integer()),
    )
    op.execute(
        entra_directory_sync_state.insert().values(
            id="singleton",
            created_at=now,
            updated_at=now,
            last_attempted_at=None,
            last_success_at=None,
            last_error="",
            users_retrieved=0,
            created_count=0,
            updated_count=0,
            removed_count=0,
        )
    )


def downgrade() -> None:
    op.drop_table("entra_directory_sync_state")
