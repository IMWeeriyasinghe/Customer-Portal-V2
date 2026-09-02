"""
Operational configuration and precedence resolution for derived Business
Partner / Client Manager access. See docs/DERIVED_ACCESS_ROLLOUT.md.

Deliberately has NO dependency on app.services.derived_access (which
itself depends on app.services.scope) - this module is imported directly
by app.services.scope and app.api.deps on the request hot path, and
importing derived_access here would create an import cycle
(scope -> derived_access_config -> derived_access -> scope). The
state-changing workflow actions that DO need derived_access.reconcile_all
(Preview / Reconcile all / Activate / Pause / etc.) live in
app.services.derived_access_workflow instead.

Configuration precedence (resolve_effective_config), strongest first:
  1. DERIVED_ACCESS_EMERGENCY_DISABLE (env var) - always wins. A database
     row can never re-enable derived access while this is set.
  2. The derived_access_config database row, if one exists - the normal,
     day-to-day source of truth once this feature has been migrated in.
  3. The legacy DERIVED_ACCESS_READ_ENABLED / _LOGIN_RECONCILE_ENABLED /
     _SYNC_RECONCILE_ENABLED settings (env var / Bicep) - only used when
     no row exists yet (a database that predates this migration, or a
     unit test that builds its own schema without running migrations).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.derived_access_config import (
    PHASE_ACTIVE,
    PHASE_NEW,
    PHASE_PAUSED,
    PHASE_RECONCILED,
    SINGLETON_ID,
    DerivedAccessConfig,
)

# Plain-English states surfaced to a Portal Administrator (raw phase/flag
# values are secondary/technical detail, never the primary UI).
DISPLAY_ACTIVE = "Active"
DISPLAY_PAUSED = "Paused"
DISPLAY_RECONCILIATION_REQUIRED = "Reconciliation required"
DISPLAY_ERROR = "Error"

logger = logging.getLogger("app.derived_access_config")


class DerivedAccessTransitionError(Exception):
    """An admin action was attempted out of the guided workflow's valid
    order (e.g. Activate before a successful Reconcile). The caller (an
    API endpoint) is expected to turn this into 403."""


@dataclass(frozen=True)
class EffectiveDerivedAccessConfig:
    read_enabled: bool
    sync_reconcile_enabled: bool
    login_reconcile_enabled: bool
    # "emergency_override" | "database" | "deployment_default"
    source: str
    phase: str
    auto_maintenance_enabled: bool


def get_or_create_config(db: Session) -> DerivedAccessConfig:
    """Fetch the singleton row, creating it (phase=NEW, maintenance off)
    if this database predates the migration's data step - never silently
    activates anything."""
    row = db.query(DerivedAccessConfig).filter(DerivedAccessConfig.id == SINGLETON_ID).first()
    if row is None:
        row = DerivedAccessConfig(id=SINGLETON_ID, phase=PHASE_NEW, auto_maintenance_enabled=False)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def resolve_effective_config(
    db: Session, settings: Settings | None = None
) -> EffectiveDerivedAccessConfig:
    settings = settings or get_settings()

    if settings.derived_access_emergency_disable:
        return EffectiveDerivedAccessConfig(
            read_enabled=False,
            sync_reconcile_enabled=False,
            login_reconcile_enabled=False,
            source="emergency_override",
            phase=PHASE_PAUSED,
            auto_maintenance_enabled=False,
        )

    try:
        row = db.query(DerivedAccessConfig).filter(DerivedAccessConfig.id == SINGLETON_ID).first()
    except DatabaseError:
        # The table does not exist yet - new code is live but the
        # migration (c4d6e8a0b2f3) has not run in this database. Fall back
        # to the deployment-default env-var behaviour so nothing 500s
        # during the deploy window. Rollback so the caller's session is
        # usable again.
        db.rollback()
        logger.warning(
            "derived_access_config table not present - falling back to DERIVED_ACCESS_* settings"
        )
        row = None

    if row is None:
        # No migration has run yet in this database (or a test built its
        # own schema without it) - fall back to the pre-existing env-var
        # behaviour so nothing regresses.
        #
        # The three effective flags are passed straight through, kept
        # INDEPENDENT exactly as they were before this feature (the sync
        # and login reconcile stages have always been gated separately).
        # The `phase` / `auto_maintenance_enabled` fields here are a
        # best-effort projection for display only; for a mixed flag set
        # (e.g. read off but sync on) they can look internally
        # inconsistent with the effective booleans. That state is
        # transient - it only exists between this code going live and
        # migration c4d6e8a0b2f3 running, after which the database branch
        # below (always internally consistent) takes over. The migration's
        # data step refuses a mixed sync/login set, so no seeded row can
        # carry the inconsistency forward.
        return EffectiveDerivedAccessConfig(
            read_enabled=settings.derived_access_read_enabled,
            sync_reconcile_enabled=settings.derived_access_sync_reconcile_enabled,
            login_reconcile_enabled=settings.derived_access_login_reconcile_enabled,
            source="deployment_default",
            phase=PHASE_ACTIVE if settings.derived_access_read_enabled else PHASE_NEW,
            auto_maintenance_enabled=(
                settings.derived_access_sync_reconcile_enabled
                or settings.derived_access_login_reconcile_enabled
            ),
        )

    active = row.phase == PHASE_ACTIVE
    return EffectiveDerivedAccessConfig(
        read_enabled=active,
        sync_reconcile_enabled=active and row.auto_maintenance_enabled,
        login_reconcile_enabled=active and row.auto_maintenance_enabled,
        source="database",
        phase=row.phase,
        auto_maintenance_enabled=row.auto_maintenance_enabled,
    )


def get_display_state(effective: EffectiveDerivedAccessConfig) -> str:
    """Plain-English label for the Admin UI's primary status display."""
    if effective.source == "emergency_override":
        return DISPLAY_PAUSED
    if effective.phase not in (PHASE_NEW, PHASE_RECONCILED, PHASE_ACTIVE, PHASE_PAUSED):
        return DISPLAY_ERROR  # defensive - an unrecognised phase value
    if effective.phase == PHASE_ACTIVE:
        return DISPLAY_ACTIVE
    if effective.phase == PHASE_PAUSED:
        return DISPLAY_PAUSED
    return DISPLAY_RECONCILIATION_REQUIRED  # NEW or RECONCILED-but-not-yet-activated
