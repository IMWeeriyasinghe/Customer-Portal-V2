"""add derived_access_config (operational config for derived access)

New single-row table (id is always "singleton") that becomes the
authoritative, audited, database-backed control for the derived Business
Partner / Client Manager feature - see
app/services/derived_access_config.py and docs/DERIVED_ACCESS_ROLLOUT.md.
Replaces controlling this feature only through hidden App Service
settings (DERIVED_ACCESS_READ_ENABLED / _LOGIN_RECONCILE_ENABLED /
_SYNC_RECONCILE_ENABLED remain as deployment defaults, used only when no
row is present, and the new DERIVED_ACCESS_EMERGENCY_DISABLE env var
still overrides everything unconditionally).

Idempotent data step: seeds the singleton row from THIS environment's
*current* DERIVED_ACCESS_* settings at migration time, so the migration
never changes observable behaviour by itself:
  - Dev today runs all three flags true -> seeded phase=ACTIVE,
    auto_maintenance_enabled=True (its current enabled state).
  - UAT/Production today run all three flags false -> seeded phase=NEW,
    auto_maintenance_enabled=False (their current disabled state).
Both resolve to the exact same effective read/sync-reconcile/login-
reconcile booleans as before this migration ran (see
resolve_effective_config's phase==ACTIVE / auto_maintenance_enabled
mapping) - additive and behaviourally inert on its own.

Additive only. Downgrade drops the table (the operational state is fully
re-derivable from a fresh reconcile - no risk of losing BambooHR-sourced
data, only losing the manual control history).

Revision ID: c4d6e8a0b2f3
Revises: f2a3b4c5d6e7
Create Date: 2026-09-02 15:00:00.000000

"""
from datetime import UTC, datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4d6e8a0b2f3"
down_revision: Union[str, Sequence[str], None] = "f2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SINGLETON_ID = "singleton"


def upgrade() -> None:
    op.create_table(
        "derived_access_config",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("phase", sa.String(length=16), nullable=False, server_default="NEW"),
        sa.Column(
            "auto_maintenance_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("last_reconcile_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reconcile_result", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("last_reconcile_actor_id", sa.Uuid(), nullable=True),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Read this environment's CURRENT flags at migration time - not
    # invented, not assumed - and translate them into the equivalent new
    # state, so upgrading never changes what's actually enabled.
    from app.core.config import get_settings

    settings = get_settings()
    now = datetime.now(UTC)
    if settings.derived_access_read_enabled:
        phase = "ACTIVE"
        auto = bool(
            settings.derived_access_sync_reconcile_enabled
            or settings.derived_access_login_reconcile_enabled
        )
        last_reconcile_at = now
    else:
        phase = "NEW"
        auto = False
        last_reconcile_at = None

    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO derived_access_config "
            "(id, phase, auto_maintenance_enabled, last_reconcile_result, last_reconcile_at, "
            "created_at, updated_at) "
            "VALUES (:id, :phase, :auto, '{}', :lra, :now, :now)"
        ),
        {
            "id": _SINGLETON_ID,
            "phase": phase,
            "auto": auto,
            "lra": last_reconcile_at,
            "now": now,
        },
    )


def downgrade() -> None:
    op.drop_table("derived_access_config")
