"""announcement title/subtitle rich text: widen subtitle + NVARCHAR

Portal announcement title/subtitle now accept limited inline HTML
(sanitized on write - app/services/html_sanitize.py) plus emoji. Two
schema consequences:

  * emoji / non-Latin1 text needs NVARCHAR on SQL Server - a plain
    VARCHAR column silently stores '?' for them. Switch title, subtitle,
    cta_label, alt_text and attachment_name to Unicode.
  * subtitle now carries a little markup overhead, so widen 512 -> 4096.

On SQLite (dev) Unicode and String both render as TEXT/VARCHAR, so the
batch rebuild is a no-op in effect; on Azure SQL (uat/prod) it emits the
real ALTER COLUMN ... NVARCHAR statements. No data is lost either way -
existing ASCII content fits unchanged.

Revision ID: d1e2f3a4b5c6
Revises: c2d3e4f5a6b7
Create Date: 2026-08-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd1e2f3a4b5c6'
down_revision: Union[str, Sequence[str], None] = 'c2d3e4f5a6b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# (column, unicode_len, string_len, has_empty_server_default)
_COLUMNS = [
    ("title", 256, 256, False),
    ("subtitle", 4096, 512, False),
    ("cta_label", 128, 128, False),
    ("alt_text", 256, 256, True),
    ("attachment_name", 256, 256, True),
]


def upgrade() -> None:
    with op.batch_alter_table("portal_announcements") as batch_op:
        for name, unicode_len, string_len, has_default in _COLUMNS:
            batch_op.alter_column(
                name,
                type_=sa.Unicode(length=unicode_len),
                existing_type=sa.String(length=string_len),
                existing_nullable=False,
                existing_server_default=(sa.text("''") if has_default else None),
            )


def downgrade() -> None:
    with op.batch_alter_table("portal_announcements") as batch_op:
        for name, unicode_len, string_len, has_default in _COLUMNS:
            batch_op.alter_column(
                name,
                type_=sa.String(length=string_len),
                existing_type=sa.Unicode(length=unicode_len),
                existing_nullable=False,
                existing_server_default=(sa.text("''") if has_default else None),
            )
