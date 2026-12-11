"""Team Member Leave Approval schema (v2.28.0, CP-03)

- leave_requests: bamboo_created_at, bamboo_updated_at, bamboo_last_changed_by,
  approve_action, bypass_action, request_version (all nullable).
- leave_approval_decisions: decision ledger. active_key is UNIQUE among
  non-NULL values (in-flight decision per request). SQLite treats NULLs as
  distinct in a unique index; Azure SQL needs a FILTERED unique index.
- leave_approval_notifications: UNIQUE (leave_request_id, recipient_user_id,
  request_version).

  actor_attribution and the pending_* reconciliation columns record WHO
  caused an outcome separately from whether it is confirmed (added before
  first deployment; also added to a pre-existing table, guarded).

Guarded and idempotent. Downgrade refuses when either ledger holds rows.

Revision ID: ad3e4f5a6b72
Revises: ac2d3e4f5a61
Create Date: 2026-12-10 00:00:01.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ad3e4f5a6b72"
down_revision: str | Sequence[str] | None = "ac2d3e4f5a61"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LR = "leave_requests"
_NEW_LR_COLUMNS = (
    ("bamboo_created_at", sa.DateTime(timezone=True)),
    ("bamboo_updated_at", sa.DateTime(timezone=True)),
    ("bamboo_last_changed_by", sa.String(64)),
    ("approve_action", sa.Boolean()),
    ("bypass_action", sa.Boolean()),
    ("request_version", sa.String(64)),
)


_DECISION_EXTRA_COLUMNS = (
    ("actor_attribution", sa.String(16), ""),
    ("pending_version", sa.String(64), ""),
    ("pending_reads", sa.Integer(), "0"),
    ("pending_sync_reads", sa.Integer(), "0"),
    ("last_pending_read_at", sa.DateTime(timezone=True), None),
)


def _extra_column(name: str, type_, default: str | None) -> sa.Column:
    if default is None:
        return sa.Column(name, type_, nullable=True)
    return sa.Column(name, type_, nullable=False, server_default=default)


def _has(table: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(table)


def _cols(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    existing = _cols(_LR)
    missing = [(n, t) for n, t in _NEW_LR_COLUMNS if n not in existing]
    if missing:
        with op.batch_alter_table(_LR) as batch:
            for name, type_ in missing:
                batch.add_column(sa.Column(name, type_, nullable=True))

    if not _has("leave_approval_decisions"):
        op.create_table(
            "leave_approval_decisions",
            sa.Column("id", sa.Uuid(), primary_key=True),
            *_timestamps(),
            sa.Column("leave_request_id", sa.Uuid(), sa.ForeignKey("leave_requests.id"), nullable=False),
            sa.Column("active_key", sa.String(64), nullable=True),
            sa.Column("bamboo_request_id", sa.String(64), nullable=False),
            sa.Column("employee_id", sa.Uuid(), sa.ForeignKey("employees.id"), nullable=False),
            sa.Column("client_id", sa.Uuid(), sa.ForeignKey("clients.id"), nullable=True),
            sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("actor_authority", sa.String(32), nullable=False),
            sa.Column("decision", sa.String(16), nullable=False),
            sa.Column("note", sa.String(1024), nullable=False, server_default=""),
            sa.Column("request_version", sa.String(64), nullable=False),
            sa.Column("state", sa.String(16), nullable=False),
            sa.Column("bamboo_http_status", sa.Integer(), nullable=True),
            sa.Column("error_category", sa.String(64), nullable=False, server_default=""),
            sa.Column("confirmed_bamboo_status", sa.String(32), nullable=False, server_default=""),
            sa.Column("correlation_id", sa.String(64), nullable=False),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            *[_extra_column(n, t, d) for n, t, d in _DECISION_EXTRA_COLUMNS],
        )
        for col in ("leave_request_id", "bamboo_request_id", "employee_id", "client_id",
                    "actor_user_id", "state", "correlation_id"):
            op.create_index(f"ix_leave_approval_decisions_{col}", "leave_approval_decisions", [col])
        if bind.dialect.name == "mssql":
            op.execute(sa.text(
                "CREATE UNIQUE INDEX ix_leave_approval_decisions_active_key ON leave_approval_decisions "
                "(active_key) WHERE active_key IS NOT NULL"
            ))
        else:
            op.create_index("ix_leave_approval_decisions_active_key", "leave_approval_decisions",
                            ["active_key"], unique=True)

    else:
        have = _cols("leave_approval_decisions")
        add = [(n, t, d) for n, t, d in _DECISION_EXTRA_COLUMNS if n not in have]
        if add:
            with op.batch_alter_table("leave_approval_decisions") as batch:
                for name, type_, default in add:
                    batch.add_column(_extra_column(name, type_, default))

    if not _has("leave_approval_notifications"):
        op.create_table(
            "leave_approval_notifications",
            sa.Column("id", sa.Uuid(), primary_key=True),
            *_timestamps(),
            sa.Column("leave_request_id", sa.Uuid(), sa.ForeignKey("leave_requests.id"), nullable=False),
            sa.Column("recipient_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("request_version", sa.String(64), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.String(512), nullable=False, server_default=""),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("leave_request_id", "recipient_user_id", "request_version",
                                name="uq_leave_notif_req_rcpt_ver"),
        )
        for col in ("leave_request_id", "recipient_user_id", "status"):
            op.create_index(f"ix_leave_approval_notifications_{col}", "leave_approval_notifications", [col])


def downgrade() -> None:
    bind = op.get_bind()
    rows = 0
    for t in ("leave_approval_decisions", "leave_approval_notifications"):
        if _has(t):
            rows += bind.execute(sa.text(f"SELECT COUNT(*) FROM {t}")).scalar() or 0
    if rows:
        raise RuntimeError(
            f"Refusing to downgrade: {rows} Team Member Leave Approval ledger row(s) exist (audit evidence). "
            "Disable the LEAVE_APPROVAL_* / BAMBOO_LEAVE_WRITEBACK_ENABLED flags instead."
        )
    for t in ("leave_approval_notifications", "leave_approval_decisions"):
        if _has(t):
            op.drop_table(t)
    present = [n for n, _ in _NEW_LR_COLUMNS if n in _cols(_LR)]
    if present:
        with op.batch_alter_table(_LR) as batch:
            for name in present:
                batch.drop_column(name)
