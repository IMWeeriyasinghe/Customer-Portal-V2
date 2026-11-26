"""v2.25.0: fulfilment tracking, stage transitions, notification outbox, runtime config (2026-11-26)

Additive migration — all new tables and columns are nullable.
No data backfill; migration is instantaneous on Azure SQL Serverless.

New columns on merchandise_requests:
  fulfilment_stage                VARCHAR(32)      NULL
  fulfilment_stage_name           VARCHAR(60)      NULL
  fulfilment_last_stage_changed_at DATETIMEOFFSET  NULL
  fulfilment_last_sync_at         DATETIMEOFFSET   NULL
  notification_eligible_since     DATETIMEOFFSET   NULL

New tables:
  merchandise_stage_transitions   – fulfilment stage change history
  merchandise_notification_events – reliable notification outbox
  portal_runtime_config           – DB-backed runtime configuration

New index:
  ix_mr_requested_by_created on merchandise_requests(requested_by_user_id, created_at, id)

RBAC: adds merchandise_requests.manage permission.

Downgrade: non-reversible (raises RuntimeError).
"""
from __future__ import annotations

from typing import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5v2"
down_revision: str | Sequence[str] | None = "a3b4c5d6e7f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_IS_SQLITE = lambda conn: conn.dialect.name == "sqlite"  # noqa: E731


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"

    # ------------------------------------------------------------------
    # merchandise_requests: 5 new columns
    # ------------------------------------------------------------------
    with op.batch_alter_table("merchandise_requests") as batch_op:
        if is_sqlite:
            batch_op.add_column(sa.Column("fulfilment_stage", sa.String(32), nullable=True))
            batch_op.add_column(sa.Column("fulfilment_stage_name", sa.String(60), nullable=True))
            batch_op.add_column(sa.Column("fulfilment_last_stage_changed_at", sa.DateTime(timezone=True), nullable=True))
            batch_op.add_column(sa.Column("fulfilment_last_sync_at", sa.DateTime(timezone=True), nullable=True))
            batch_op.add_column(sa.Column("notification_eligible_since", sa.DateTime(timezone=True), nullable=True))
        else:
            # Azure SQL: guarded IF NOT EXISTS blocks, one column at a time
            conn.execute(sa.text(
                "IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('merchandise_requests')"
                " AND name='fulfilment_stage')"
                " ALTER TABLE merchandise_requests ADD fulfilment_stage VARCHAR(32) NULL;"
            ))
            conn.execute(sa.text(
                "IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('merchandise_requests')"
                " AND name='fulfilment_stage_name')"
                " ALTER TABLE merchandise_requests ADD fulfilment_stage_name VARCHAR(60) NULL;"
            ))
            conn.execute(sa.text(
                "IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('merchandise_requests')"
                " AND name='fulfilment_last_stage_changed_at')"
                " ALTER TABLE merchandise_requests ADD fulfilment_last_stage_changed_at DATETIMEOFFSET NULL;"
            ))
            conn.execute(sa.text(
                "IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('merchandise_requests')"
                " AND name='fulfilment_last_sync_at')"
                " ALTER TABLE merchandise_requests ADD fulfilment_last_sync_at DATETIMEOFFSET NULL;"
            ))
            conn.execute(sa.text(
                "IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID('merchandise_requests')"
                " AND name='notification_eligible_since')"
                " ALTER TABLE merchandise_requests ADD notification_eligible_since DATETIMEOFFSET NULL;"
            ))

    # Index for My Requests pagination query
    if is_sqlite:
        op.create_index(
            "ix_mr_requested_by_created",
            "merchandise_requests",
            ["requester_user_id", "created_at", "id"],
        )
    else:
        conn.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='ix_mr_requested_by_created')"
            " CREATE INDEX ix_mr_requested_by_created"
            " ON merchandise_requests(requester_user_id, created_at DESC, id DESC);"
        ))

    # ------------------------------------------------------------------
    # merchandise_stage_transitions
    # ------------------------------------------------------------------
    if is_sqlite:
        op.create_table(
            "merchandise_stage_transitions",
            sa.Column("id", sa.String(36), primary_key=True, server_default=sa.text("(lower(hex(randomblob(16))))")),
            sa.Column("request_id", sa.String(36), sa.ForeignKey("merchandise_requests.id"), nullable=False),
            sa.Column("from_stage", sa.String(32), nullable=True),
            sa.Column("to_stage", sa.String(32), nullable=False),
            sa.Column("to_stage_name", sa.String(60), nullable=True),
            sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("hubspot_updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_mst_request_id", "merchandise_stage_transitions", ["request_id"])
    else:
        conn.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.objects WHERE name='merchandise_stage_transitions' AND type='U')"
            " BEGIN"
            "  CREATE TABLE merchandise_stage_transitions ("
            "    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID() PRIMARY KEY,"
            "    request_id UNIQUEIDENTIFIER NOT NULL,"
            "    from_stage VARCHAR(32) NULL,"
            "    to_stage VARCHAR(32) NOT NULL,"
            "    to_stage_name VARCHAR(60) NULL,"
            "    observed_at DATETIMEOFFSET NOT NULL DEFAULT GETUTCDATE(),"
            "    hubspot_updated_at DATETIMEOFFSET NULL,"
            "    CONSTRAINT fk_mst_request FOREIGN KEY (request_id)"
            "      REFERENCES merchandise_requests(id)"
            "  );"
            "  CREATE INDEX ix_mst_request_id ON merchandise_stage_transitions(request_id);"
            " END;"
        ))

    # ------------------------------------------------------------------
    # merchandise_notification_events
    # ------------------------------------------------------------------
    if is_sqlite:
        op.create_table(
            "merchandise_notification_events",
            sa.Column("id", sa.String(36), primary_key=True, server_default=sa.text("(lower(hex(randomblob(16))))")),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("source_id", sa.String(36), nullable=False),
            sa.Column("transition_id", sa.String(36), nullable=True),
            sa.Column("idempotency_key", sa.String(128), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("claimed_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("worker_id", sa.String(64), nullable=True),
            sa.Column("recipient_snapshot", sa.Unicode(4000), nullable=True),
            sa.Column("delivered_to", sa.Unicode(4000), nullable=True),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True),
            sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
            sa.Column("last_error", sa.Unicode(512), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("idempotency_key", name="uq_mne_idempotency_key"),
        )
        op.create_index("ix_mne_claimable", "merchandise_notification_events", ["status", "claimed_until"])
        op.create_index("ix_mne_source_id", "merchandise_notification_events", ["source_id"])
    else:
        conn.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.objects WHERE name='merchandise_notification_events' AND type='U')"
            " BEGIN"
            "  CREATE TABLE merchandise_notification_events ("
            "    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID() PRIMARY KEY,"
            "    event_type VARCHAR(64) NOT NULL,"
            "    source_id UNIQUEIDENTIFIER NOT NULL,"
            "    transition_id UNIQUEIDENTIFIER NULL,"
            "    idempotency_key VARCHAR(128) NOT NULL,"
            "    status VARCHAR(24) NOT NULL DEFAULT 'pending',"
            "    claimed_until DATETIMEOFFSET NULL,"
            "    worker_id VARCHAR(64) NULL,"
            "    recipient_snapshot NVARCHAR(4000) NULL,"
            "    delivered_to NVARCHAR(4000) NULL,"
            "    sent_at DATETIMEOFFSET NULL,"
            "    retry_after DATETIMEOFFSET NULL,"
            "    attempts INT NOT NULL DEFAULT 0,"
            "    last_error NVARCHAR(512) NULL,"
            "    created_at DATETIMEOFFSET NOT NULL DEFAULT GETUTCDATE(),"
            "    updated_at DATETIMEOFFSET NOT NULL DEFAULT GETUTCDATE(),"
            "    CONSTRAINT uq_mne_idempotency_key UNIQUE (idempotency_key)"
            "  );"
            "  CREATE INDEX ix_mne_claimable ON merchandise_notification_events(status, claimed_until);"
            "  CREATE INDEX ix_mne_source_id ON merchandise_notification_events(source_id);"
            " END;"
        ))

    # ------------------------------------------------------------------
    # portal_runtime_config
    # ------------------------------------------------------------------
    if is_sqlite:
        op.create_table(
            "portal_runtime_config",
            sa.Column("config_key", sa.String(64), primary_key=True),
            sa.Column("environment", sa.String(32), primary_key=True),
            sa.Column("value", sa.Unicode(4000), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_by_user_id", sa.String(36), nullable=True),
        )
    else:
        conn.execute(sa.text(
            "IF NOT EXISTS (SELECT 1 FROM sys.objects WHERE name='portal_runtime_config' AND type='U')"
            " BEGIN"
            "  CREATE TABLE portal_runtime_config ("
            "    config_key VARCHAR(64) NOT NULL,"
            "    environment VARCHAR(32) NOT NULL,"
            "    value NVARCHAR(4000) NOT NULL,"
            "    updated_at DATETIMEOFFSET NOT NULL DEFAULT GETUTCDATE(),"
            "    updated_by_user_id UNIQUEIDENTIFIER NULL,"
            "    CONSTRAINT pk_prc PRIMARY KEY (config_key, environment)"
            "  );"
            " END;"
        ))

    # ------------------------------------------------------------------
    # RBAC: merchandise_requests.manage permission
    # ------------------------------------------------------------------
    # SQLite uses 'key' unquoted; Azure SQL requires [key] — both dialects accept
    # the same column name here since SQLite doesn't reserve 'key'.
    op.execute(sa.text(
        "INSERT INTO permissions (id, key, description, created_at, updated_at) "
        "SELECT lower(hex(randomblob(4)))||'-'||lower(hex(randomblob(2)))||'-4'||"
        "substr(lower(hex(randomblob(2))),2)||'-'||"
        "substr('89ab',abs(random())%4+1,1)||substr(lower(hex(randomblob(2))),2)||'-'||"
        "lower(hex(randomblob(6))), "
        "'merchandise_requests.manage', "
        "'Configure merchandise request settings: HubSpot default owner and notification recipients.', "
        "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
        "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE key='merchandise_requests.manage');"
    ) if is_sqlite else sa.text(
        "INSERT INTO permissions (id, [key], description, created_at, updated_at) "
        "SELECT NEWID(), 'merchandise_requests.manage', "
        "'Configure merchandise request settings: HubSpot default owner and notification recipients.', "
        "GETUTCDATE(), GETUTCDATE() "
        "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE [key]='merchandise_requests.manage');"
    ))
    # Grant to portal_administrator role
    op.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id, created_at, updated_at) "
        "SELECT r.id, p.id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
        "FROM roles r, permissions p "
        "WHERE r.key='portal_administrator' AND p.key='merchandise_requests.manage' "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM role_permissions rp WHERE rp.role_id=r.id AND rp.permission_id=p.id"
        ");"
    ) if is_sqlite else sa.text(
        "INSERT INTO role_permissions (role_id, permission_id, created_at, updated_at) "
        "SELECT r.id, p.id, GETUTCDATE(), GETUTCDATE() "
        "FROM roles r CROSS JOIN permissions p "
        "WHERE r.[key]='portal_administrator' AND p.[key]='merchandise_requests.manage' "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM role_permissions rp WHERE rp.role_id=r.id AND rp.permission_id=p.id"
        ");"
    ))


def downgrade() -> None:
    raise RuntimeError(
        "v2.25.0 schema changes are not reversible. "
        "Restore from the pre-migration DB backup (az sql db copy)."
    )
