"""Team Member Leave Approval: in-app notification inbox (v2.31.0)

Creates ``leave_approval_inbox``: one row per (leave request, approver,
request_version) with durable per-user read state (``read_at``) and the
lifecycle resolution (``resolved_at`` / ``resolution``). Independent of the
email ledger ``leave_approval_notifications``. Guarded and idempotent;
cross-dialect (SQLite + Azure SQL).

Downgrade refuses while any row exists: the rows are the record of which
approver was told about which request and when they read it.

Revision ID: b06c7d8e9fa5
Revises: af5b6c7d8e94
Create Date: 2026-12-11 00:00:03.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b06c7d8e9fa5"
down_revision: str | Sequence[str] | None = "af5b6c7d8e94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_T = "leave_approval_inbox"


def _has() -> bool:
    return sa.inspect(op.get_bind()).has_table(_T)


def upgrade() -> None:
    if _has():
        return
    op.create_table(
        _T,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("leave_request_id", sa.Uuid(), sa.ForeignKey("leave_requests.id"), nullable=False),
        sa.Column("recipient_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_version", sa.String(64), nullable=False),
        sa.Column("baseline", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.String(32), nullable=False, server_default=""),
        sa.UniqueConstraint(
            "leave_request_id", "recipient_user_id", "request_version", name="uq_leave_inbox_req_rcpt_ver"
        ),
    )
    for col in ("leave_request_id", "recipient_user_id", "resolved_at"):
        op.create_index(f"ix_{_T}_{col}", _T, [col])


def downgrade() -> None:
    if not _has():
        return
    n = op.get_bind().execute(sa.text(f"SELECT COUNT(*) FROM {_T}")).scalar() or 0
    if n:
        raise RuntimeError(
            f"Refusing to downgrade: {n} in-app leave approval notification row(s) exist (who was told "
            "about which request and when it was read). Disable LEAVE_APPROVAL_UI_ENABLED instead."
        )
    op.drop_table(_T)
