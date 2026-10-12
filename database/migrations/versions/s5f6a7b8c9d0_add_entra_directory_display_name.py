"""add entra_directory.display_name (2.13.1 Entra match display name)

One new additive column. Microsoft Graph's displayName is a clean,
human-readable name (e.g. "Aaron Hore") distinct from userPrincipalName,
which for a B2B guest is a synthesized "user_domain.com#EXT#@tenant.
onmicrosoft.com" string - confirmed live in Dev (v2.13.0) to be exactly
what the "Eligible recipients" Name column was falling back to for anyone
who hadn't signed in yet, since the Graph client never requested
displayName in the first place. No backfill needed - existing rows simply
read as an empty string (falls back to upn, today's behaviour) until the
next directory sync populates it.

Revision ID: s5f6a7b8c9d0
Revises: r4e5f6a7b8c9
Create Date: 2026-10-12 12:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "s5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "r4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "entra_directory",
        sa.Column("display_name", sa.String(length=256), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("entra_directory", "display_name")
