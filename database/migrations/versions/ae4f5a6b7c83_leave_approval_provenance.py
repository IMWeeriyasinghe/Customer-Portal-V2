"""Team Member Leave Approval provenance (v2.29.0)

- leave_approval_decisions: origin, actor_name, actor_email (immutable
  snapshot of the human approver) and integration_actor (BambooHR technical
  identity, never shown as the approver). Existing rows are portal rows, so
  origin defaults to "customer_portal"; their snapshot is backfilled from
  users once (best effort, empty when unavailable).
- leave_external_decisions: append-only record of final statuses the sync
  observed in BambooHR without verifiable portal attribution. UNIQUE
  dedupe_key makes repeated syncs idempotent.

Guarded, additive and idempotent. Downgrade refuses when provenance
evidence exists (any external decision row, or any decision row), because
dropping it would destroy audit evidence.

Revision ID: ae4f5a6b7c83
Revises: ad3e4f5a6b72
Create Date: 2026-12-11 00:00:01.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ae4f5a6b7c83"
down_revision: str | Sequence[str] | None = "ad3e4f5a6b72"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LAD = "leave_approval_decisions"
_LED = "leave_external_decisions"
_NEW_COLUMNS = (
    ("origin", sa.String(16), "customer_portal"),
    ("actor_name", sa.String(255), ""),
    ("actor_email", sa.String(320), ""),
    ("integration_actor", sa.String(64), ""),
)


def _has(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _cols(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    have = _cols(_LAD)
    add = [(n, t, d) for n, t, d in _NEW_COLUMNS if n not in have]
    if add:
        with op.batch_alter_table(_LAD) as batch:
            for name, type_, default in add:
                batch.add_column(sa.Column(name, type_, nullable=False, server_default=default))
        if any(n == "actor_name" for n, _, _ in add):
            # One-time best-effort snapshot for pre-v2.29.0 rows.
            op.execute(sa.text(
                "UPDATE leave_approval_decisions SET "
                "actor_name = COALESCE((SELECT u.display_name FROM users u "
                "WHERE u.id = leave_approval_decisions.actor_user_id), ''), "
                "actor_email = COALESCE((SELECT u.email FROM users u "
                "WHERE u.id = leave_approval_decisions.actor_user_id), '')"
            ))

    if not _has(_LED):
        op.create_table(
            _LED,
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("leave_request_id", sa.Uuid(), sa.ForeignKey("leave_requests.id"), nullable=False),
            sa.Column("bamboo_request_id", sa.String(64), nullable=False),
            sa.Column("employee_id", sa.Uuid(), sa.ForeignKey("employees.id"), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("bamboo_updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("dedupe_key", sa.String(160), nullable=False),
            sa.Column("origin", sa.String(16), nullable=False),
            sa.Column("integration_actor", sa.String(64), nullable=False, server_default=""),
            sa.Column("approver_name", sa.String(255), nullable=False, server_default=""),
            sa.Column("approver_email", sa.String(320), nullable=False, server_default=""),
            sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("audited_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("dedupe_key", name="uq_leave_external_decisions_dedupe_key"),
        )
        for col in ("leave_request_id", "bamboo_request_id", "employee_id"):
            op.create_index(f"ix_{_LED}_{col}", _LED, [col])


def downgrade() -> None:
    bind = op.get_bind()
    rows = 0
    for t in (_LAD, _LED):
        if _has(t):
            rows += bind.execute(sa.text(f"SELECT COUNT(*) FROM {t}")).scalar() or 0
    if rows:
        raise RuntimeError(
            f"Refusing to downgrade: {rows} leave approval provenance row(s) exist (audit evidence)."
        )
    if _has(_LED):
        op.drop_table(_LED)
    present = [n for n, _, _ in _NEW_COLUMNS if n in _cols(_LAD)]
    if present:
        with op.batch_alter_table(_LAD) as batch:
            for name in present:
                batch.drop_column(name)
