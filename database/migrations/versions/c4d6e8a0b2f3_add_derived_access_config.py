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

The new model has a single "automatic maintenance" bit, not the two
independent sync/login flags. Inertness therefore only holds when
DERIVED_ACCESS_SYNC_RECONCILE_ENABLED and _LOGIN_RECONCILE_ENABLED
currently agree (every real environment: all-on or all-off). The data
step raises if they disagree rather than silently collapsing them.

Additive only. Downgrade drops the table (the operational state is fully
re-derivable from a fresh reconcile - no risk of losing BambooHR-sourced
data, only losing the manual control history).

WARNING - downgrade is not state-preserving: on a later re-upgrade the
data step re-reads the CURRENT DERIVED_ACCESS_* env flags. If an operator
had turned derived access on purely through the admin workflow (env flags
still false, as in UAT/Prod), a downgrade + re-upgrade silently resets
phase to NEW and derived access is OFF again until re-activated. Treat a
downgrade in an environment where the workflow has been used as an
operational event that needs the admin to Reconcile + Activate afterwards.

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
    # Read this environment's CURRENT flags at migration time - not
    # invented, not assumed - and translate them into the equivalent new
    # state, so upgrading never changes what's actually enabled. Done
    # BEFORE create_table so a refusal (mixed flag set, below) leaves no
    # half-created table behind on a non-transactional-DDL backend.
    from app.core.config import get_settings

    settings = get_settings()
    now = datetime.now(UTC)

    read = settings.derived_access_read_enabled
    sync_rec = settings.derived_access_sync_reconcile_enabled
    login_rec = settings.derived_access_login_reconcile_enabled

    # The new model has ONE "automatic maintenance" bit, not two. Seeding
    # is only provably behaviour-preserving when sync-reconcile and
    # login-reconcile currently agree (both on, or both off - which is how
    # every real environment is configured: Dev all-on, UAT/Prod all-off).
    # A mixed set would silently widen one of the two automatic paths, so
    # refuse rather than guess the operator's intent.
    if sync_rec != login_rec:
        raise RuntimeError(
            "Cannot seed derived_access_config: DERIVED_ACCESS_SYNC_RECONCILE_ENABLED "
            f"({sync_rec}) and DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED ({login_rec}) "
            "disagree. Set both to the same value before running this migration, then "
            "use the Derived Access admin controls to choose the automatic-maintenance "
            "posture explicitly."
        )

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

    if read:
        phase = "ACTIVE"
        auto = bool(sync_rec and login_rec)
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
