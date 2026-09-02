"""
The guided derived-access workflow's state-changing actions: Preview,
Reconcile all users, Activate, Pause, Enable/disable automatic
maintenance, Emergency rollback. See docs/DERIVED_ACCESS_ROLLOUT.md and
app/services/derived_access_config.py (the precedence resolver these
actions maintain).

Kept separate from derived_access_config.py to avoid an import cycle:
this module depends on app.services.derived_access (reconcile_all),
which itself depends on app.services.scope - and scope.py imports
derived_access_config.py directly for the request-hot-path resolver, so
derived_access_config.py must never import back to derived_access.py.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.derived_access_config import (
    PHASE_ACTIVE,
    PHASE_NEW,
    PHASE_PAUSED,
    PHASE_RECONCILED,
    SINGLETON_ID,
    DerivedAccessConfig,
)
from app.services.audit import record_audit_event
from app.services.derived_access import FullReconcileResult, reconcile_all
from app.services.derived_access_config import DerivedAccessTransitionError, get_or_create_config

__all__ = [
    "DerivedAccessTransitionError",
    "activate",
    "emergency_rollback",
    "pause",
    "preview",
    "reconcile_all_users",
    "set_auto_maintenance",
]


def preview(db: Session) -> dict:
    """Zero-write diagnostic: aggregate proposed Business Partner / Client
    Manager grants, revocations, ambiguous/unmatched/malformed identities.
    Never touches the config row and never leaves anything committed."""
    result: FullReconcileResult = reconcile_all(db, dry_run=True)
    db.rollback()
    return result.as_step_result(dry_run=True)


def reconcile_all_users(db: Session, *, actor_user_id: uuid.UUID) -> dict:
    """
    'Reconcile all users' - materialises grants for real (create / verify
    / revoke, respecting suppressions and quarantines - see
    app/services/derived_access.py). Always available to a Portal Admin
    regardless of the current phase; running it again later (e.g. after
    a suspected BambooHR relationship change) is expected and safe -
    reconcile_all is idempotent by construction.

    On first success (phase==NEW) this is also the transition that makes
    Activate possible. It never changes phase on its own beyond that -
    reconciling again while ACTIVE/PAUSED just refreshes the grants and
    the last-reconcile record, it does not reactivate or deactivate
    anything.
    """
    result: FullReconcileResult = reconcile_all(db, actor_user_id=actor_user_id, dry_run=False)
    step_result = result.as_step_result(dry_run=False)

    row = get_or_create_config(db)
    previous_phase = row.phase
    now = datetime.now(UTC)
    row.last_reconcile_at = now
    row.last_reconcile_result = step_result
    row.last_reconcile_actor_id = actor_user_id
    row.updated_by_user_id = actor_user_id
    if row.phase == PHASE_NEW:
        row.phase = PHASE_RECONCILED
    db.commit()
    db.refresh(row)

    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action="derived_access_config.reconcile_all",
        correlation_id=SINGLETON_ID,
        target_type="derived_access_config",
        target_id=SINGLETON_ID,
        details={
            "previous_phase": previous_phase,
            "new_phase": row.phase,
            "users_reconciled": step_result["users_reconciled"],
            "created": step_result["created"],
            "revoked": step_result["revoked"],
            "errors": len(step_result["errors"]),
        },
    )
    return step_result


def activate(db: Session, *, actor_user_id: uuid.UUID) -> DerivedAccessConfig:
    """Make reconciled grants available to portal authorization
    (compute_scope starts honouring them). Blocked until at least one
    successful full reconciliation (phase != NEW)."""
    row = get_or_create_config(db)
    if row.phase == PHASE_NEW:
        raise DerivedAccessTransitionError(
            "Run 'Reconcile all users' at least once before activating derived access."
        )
    previous_phase = row.phase
    if row.phase != PHASE_ACTIVE:
        row.phase = PHASE_ACTIVE
        row.updated_by_user_id = actor_user_id
        db.commit()
        db.refresh(row)
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            action="derived_access_config.activate",
            correlation_id=SINGLETON_ID,
            target_type="derived_access_config",
            target_id=SINGLETON_ID,
            details={"previous_phase": previous_phase, "new_phase": row.phase},
        )
    return row


def pause(db: Session, *, actor_user_id: uuid.UUID) -> DerivedAccessConfig:
    """Stop derived grants from being used, without deleting them and
    without touching any manual/admin-granted relationship. Reactivating
    later (Activate again) restores the same grants immediately - no
    re-reconcile is required."""
    row = get_or_create_config(db)
    previous_phase = row.phase
    if row.phase == PHASE_ACTIVE:
        row.phase = PHASE_PAUSED
        row.updated_by_user_id = actor_user_id
        db.commit()
        db.refresh(row)
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            action="derived_access_config.pause",
            correlation_id=SINGLETON_ID,
            target_type="derived_access_config",
            target_id=SINGLETON_ID,
            details={"previous_phase": previous_phase, "new_phase": row.phase},
        )
    return row


def set_auto_maintenance(db: Session, *, actor_user_id: uuid.UUID, enabled: bool) -> DerivedAccessConfig:
    """Reconcile access automatically during BambooHR sync AND at login.
    Enabling requires derived access to already be Active - "automatic
    login reconciliation must not be enabled while derived-access reading
    is paused" is kept true structurally (the effective flags are always
    ANDed with phase==ACTIVE in resolve_effective_config), and this guard
    additionally stops an admin from turning it on while paused and being
    surprised nothing happens. Disabling is always allowed."""
    row = get_or_create_config(db)
    if enabled and row.phase != PHASE_ACTIVE:
        raise DerivedAccessTransitionError(
            "Activate derived access before enabling automatic maintenance."
        )
    if row.auto_maintenance_enabled != enabled:
        row.auto_maintenance_enabled = enabled
        row.updated_by_user_id = actor_user_id
        db.commit()
        db.refresh(row)
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            action=(
                "derived_access_config.auto_maintenance_enabled"
                if enabled
                else "derived_access_config.auto_maintenance_disabled"
            ),
            correlation_id=SINGLETON_ID,
            target_type="derived_access_config",
            target_id=SINGLETON_ID,
            details={"phase": row.phase},
        )
    return row


def emergency_rollback(db: Session, *, actor_user_id: uuid.UUID) -> DerivedAccessConfig:
    """Immediately stop derived-access reading AND automatic maintenance,
    without deleting derived_access_grants or any audit history. Safe to
    call from any phase (a no-op if already paused with maintenance
    off)."""
    row = get_or_create_config(db)
    previous_phase = row.phase
    previous_auto = row.auto_maintenance_enabled
    changed = False
    if row.phase == PHASE_ACTIVE:
        row.phase = PHASE_PAUSED
        changed = True
    if row.auto_maintenance_enabled:
        row.auto_maintenance_enabled = False
        changed = True
    if changed:
        row.updated_by_user_id = actor_user_id
        db.commit()
        db.refresh(row)
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            action="derived_access_config.emergency_rollback",
            correlation_id=SINGLETON_ID,
            target_type="derived_access_config",
            target_id=SINGLETON_ID,
            details={
                "previous_phase": previous_phase,
                "new_phase": row.phase,
                "previous_auto_maintenance_enabled": previous_auto,
            },
        )
    return row
