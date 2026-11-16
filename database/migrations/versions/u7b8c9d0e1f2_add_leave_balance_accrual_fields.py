"""leave_balance_snapshots: BambooHR accrual/available/scheduled fields

Backlog #2 (TOIL and leave accruals displayed). The "Portal Leave Balance
Sync" custom report already returns these metrics for both the Leave
(4535) and TOIL (4526) field groups; until now the sync discarded them.

* + time_accrued Numeric(10,2) NULL        (suffix .1)
* + available_balance Numeric(10,2) NULL   (suffix .3)
* + time_scheduled Numeric(10,2) NULL      (suffix .5)
* + adjustments Numeric(10,2) NULL         (suffix .6 - stored, not shown to customers)
* + balance_effective_date Date NULL       (suffix .8)

Additive only - every column is nullable with no default, so existing
snapshots keep NULL ("not yet synced", shown as "—") until the next sync,
never a fabricated 0. Guarded: a column that already exists is skipped,
so a re-run against a partially-applied database is safe. Fully
reversible: downgrade drops only these columns (source-system values,
re-fetched on the next sync).

Revision ID: u7b8c9d0e1f2
Revises: t6a7b8c9d0e1
Create Date: 2026-11-17 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import context, op

revision: str = "u7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "t6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "leave_balance_snapshots"
_COLUMNS: tuple[tuple[str, sa.types.TypeEngine], ...] = (
    ("time_accrued", sa.Numeric(10, 2)),
    ("available_balance", sa.Numeric(10, 2)),
    ("time_scheduled", sa.Numeric(10, 2)),
    ("adjustments", sa.Numeric(10, 2)),
    ("balance_effective_date", sa.Date()),
)


def _existing_columns() -> set[str]:
    # Offline (--sql) generation - the Azure SQL procedure - has no live
    # connection to inspect; the emitted script is instead guarded by
    # Alembic's own `UPDATE alembic_version ... WHERE version_num = <prior>`
    # inside the operator's XACT_ABORT transaction.
    if context.is_offline_mode():
        return set()
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(_TABLE)}


def upgrade() -> None:
    existing = _existing_columns()
    to_add = [(name, type_) for name, type_ in _COLUMNS if name not in existing]
    if not to_add:
        return
    with op.batch_alter_table(_TABLE, schema=None) as batch_op:
        for name, type_ in to_add:
            batch_op.add_column(sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    existing = _existing_columns()
    to_drop = [name for name, _ in reversed(_COLUMNS) if name in existing]
    if not to_drop:
        return
    with op.batch_alter_table(_TABLE, schema=None) as batch_op:
        for name in to_drop:
            batch_op.drop_column(name)
