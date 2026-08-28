"""announcement title/subtitle rich text: widen subtitle + NVARCHAR

Portal announcement title/subtitle now accept limited inline HTML
(sanitized on write - app/services/html_sanitize.py) plus emoji. Two
schema consequences:

  * emoji / non-Latin1 text needs NVARCHAR on SQL Server - a plain
    VARCHAR column silently stores '?' for them. Switch title, subtitle,
    cta_label, alt_text and attachment_name to Unicode.
  * subtitle now carries a little markup overhead, so widen 512 -> 4000
    (4000 is the NVARCHAR non-MAX ceiling on SQL Server).

On SQLite (dev-local) Unicode and String both render as TEXT, so the
batch rebuild is a no-op in effect. On SQL Server (uat/prod) the two
columns that carry an auto-named DEFAULT('') constraint (alt_text,
attachment_name) can't be ALTER COLUMN-ed while that constraint exists,
so those defaults are dropped and recreated around the type change.
No data is lost either way - existing ASCII content fits unchanged.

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
    ("subtitle", 4000, 512, False),
    ("cta_label", 128, 128, False),
    ("alt_text", 256, 256, True),
    ("attachment_name", 256, 256, True),
]

_DEFAULTED = [name for name, _u, _s, has_default in _COLUMNS if has_default]

# Drop whatever the DEFAULT('') constraints are actually named on this DB
# (they're auto-named, so the name differs per environment).
_DROP_DEFAULTS_TSQL = """
DECLARE @sql nvarchar(max) = N'';
SELECT @sql = @sql + N'ALTER TABLE portal_announcements DROP CONSTRAINT '
                   + QUOTENAME(dc.name) + N'; '
FROM sys.default_constraints dc
JOIN sys.columns c
  ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID('portal_announcements')
  AND c.name IN ('alt_text', 'attachment_name');
EXEC sp_executesql @sql;
"""


def _alter_all(to_unicode: bool) -> None:
    for name, unicode_len, string_len, has_default in _COLUMNS:
        if to_unicode:
            new_type, old_type = sa.Unicode(length=unicode_len), sa.String(length=string_len)
        else:
            new_type, old_type = sa.String(length=string_len), sa.Unicode(length=unicode_len)
        op.alter_column(
            "portal_announcements",
            name,
            type_=new_type,
            existing_type=old_type,
            existing_nullable=False,
            existing_server_default=(sa.text("''") if has_default else None),
        )


def _run(to_unicode: bool) -> None:
    is_mssql = op.get_bind().dialect.name == "mssql"
    if is_mssql:
        op.execute(_DROP_DEFAULTS_TSQL)
        _alter_all(to_unicode)
        for name in _DEFAULTED:
            op.execute(f"ALTER TABLE portal_announcements ADD DEFAULT N'' FOR {name}")
    else:
        # SQLite: needs a table rebuild for any column change.
        with op.batch_alter_table("portal_announcements") as batch_op:
            for name, unicode_len, string_len, has_default in _COLUMNS:
                if to_unicode:
                    new_type, old_type = sa.Unicode(length=unicode_len), sa.String(length=string_len)
                else:
                    new_type, old_type = sa.String(length=string_len), sa.Unicode(length=unicode_len)
                batch_op.alter_column(
                    name,
                    type_=new_type,
                    existing_type=old_type,
                    existing_nullable=False,
                    existing_server_default=(sa.text("''") if has_default else None),
                )


def upgrade() -> None:
    _run(to_unicode=True)


def downgrade() -> None:
    _run(to_unicode=False)
