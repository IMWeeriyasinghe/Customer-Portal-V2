"""Team Member Leave Approval: approver snapshot source (v2.30.0)

leave_approval_decisions.actor_snapshot_source records how the approver
name/email snapshot came to be:

* "captured"   - taken from the authenticated human actor before the
  BambooHR call (v2.29.0+). Server default for new rows.
* "backfilled" - copied from the CURRENT users record by ae4f5a6b7c83 for
  rows that existed before it. Not a verified snapshot of the actor at
  decision time, so the UI must say so.
* "synthetic"  - seeded DEV acceptance-test rows (SYN- ids).

Every row present when this migration runs predates the column, so a
non-synthetic row is conservatively marked "backfilled" (DEV has BambooHR
write-back off, so no genuinely captured v2.29.x rows exist; in UAT/Prod
ae4f5a6b7c83 and this revision run together). Guarded and idempotent.

Downgrade refuses while any "backfilled" row exists: dropping the column
would erase the evidence that those names are not verified snapshots.

Revision ID: af5b6c7d8e94
Revises: ae4f5a6b7c83
Create Date: 2026-12-11 00:00:02.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "af5b6c7d8e94"
down_revision: str | Sequence[str] | None = "ae4f5a6b7c83"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LAD = "leave_approval_decisions"
_COL = "actor_snapshot_source"


def _cols() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_LAD)}


def upgrade() -> None:
    if _COL in _cols():
        return
    with op.batch_alter_table(_LAD) as batch:
        batch.add_column(
            sa.Column(_COL, sa.String(16), nullable=False, server_default="captured")
        )
    op.execute(
        sa.text(
            f"UPDATE {_LAD} SET {_COL} = CASE WHEN bamboo_request_id LIKE 'SYN-%' "
            "THEN 'synthetic' ELSE 'backfilled' END"
        )
    )


def downgrade() -> None:
    if _COL not in _cols():
        return
    n = (
        op.get_bind()
        .execute(sa.text(f"SELECT COUNT(*) FROM {_LAD} WHERE {_COL} = 'backfilled'"))
        .scalar()
        or 0
    )
    if n:
        raise RuntimeError(
            f"Refusing to downgrade: {n} leave approval decision(s) carry a backfilled (unverified) "
            "approver snapshot; dropping actor_snapshot_source would erase that evidence."
        )
    with op.batch_alter_table(_LAD) as batch:
        batch.drop_column(_COL)
