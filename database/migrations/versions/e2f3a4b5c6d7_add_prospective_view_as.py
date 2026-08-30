"""view_as_sessions: support a prospective (pre-login) target

Dev derived-access UX/authorization corrections, Task 5: an Admin can now
preview a legitimate Business Partner/Client Manager/pre-assigned identity's
future scope before they have ever signed in, through the same View-As
session/banner/audit/exit machinery used for a real provisioned user.

* target_user_id -> nullable (was NOT NULL). A prospective session has no
  `users` row to point at.
* + target_kind String(16) NOT NULL DEFAULT 'PROVISIONED' - 'PROVISIONED'
  (unchanged existing behaviour) | 'PROSPECTIVE' (new).
* + prospective_email_normalized String(320) NULL - the source identity a
  prospective session previews, set only when target_kind='PROSPECTIVE'.
* + prospective_display_name String(256) NULL - best-effort display name
  for a prospective target, so the banner never has to fall back to a
  `users` row that doesn't exist.

Additive only (nullable/defaulted columns, one FK relaxed to nullable - no
data is dropped or narrowed). Every existing row gets target_kind='PROVISIONED'
via the server_default, so existing PROVISIONED sessions are unaffected.

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-08-30 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e2f3a4b5c6d7'
down_revision: Union[str, Sequence[str], None] = 'd1e2f3a4b5c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # SQL Server can't ALTER a column from NOT NULL to NULL while it
    # participates in an FK constraint without dropping and recreating the
    # constraint - batch mode (used throughout this project's downgrades
    # for the same SQLite FK-safety reason) also handles this correctly on
    # the mssql dialect for an upgrade-time nullability relaxation.
    with op.batch_alter_table('view_as_sessions', schema=None) as batch_op:
        batch_op.alter_column(
            'target_user_id',
            existing_type=sa.Uuid(),
            nullable=True,
        )
        batch_op.add_column(
            sa.Column('target_kind', sa.String(length=16), nullable=False, server_default='PROVISIONED')
        )
        batch_op.add_column(
            sa.Column('prospective_email_normalized', sa.String(length=320), nullable=True)
        )
        batch_op.add_column(
            sa.Column('prospective_display_name', sa.String(length=256), nullable=True)
        )


def downgrade() -> None:
    """Downgrade schema.

    Refuses to run while any PROSPECTIVE row exists (that row's
    target_user_id is NULL and can't be made NOT NULL again without
    fabricating a fake user) - end/delete those sessions first. Every
    prospective session is short-lived (30 minutes, same TTL as a real
    View-As session) and never persists any derived state, so this is
    never a real operational constraint in practice.
    """
    bind = op.get_bind()
    (unresolvable,) = bind.execute(
        sa.text("SELECT COUNT(*) FROM view_as_sessions WHERE target_user_id IS NULL")
    ).fetchone()
    if unresolvable:
        raise RuntimeError(
            f"Cannot downgrade: {unresolvable} view_as_sessions row(s) have no target_user_id "
            "(a PROSPECTIVE session) - end or delete them first."
        )

    with op.batch_alter_table('view_as_sessions', schema=None) as batch_op:
        batch_op.drop_column('prospective_display_name')
        batch_op.drop_column('prospective_email_normalized')
        batch_op.drop_column('target_kind', mssql_drop_default=True)
        batch_op.alter_column(
            'target_user_id',
            existing_type=sa.Uuid(),
            nullable=False,
        )
