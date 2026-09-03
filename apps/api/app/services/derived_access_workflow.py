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

Each action commits the config-row change first and then records its
audit event in a second commit (record_audit_event commits internally) -
the same non-atomic pattern used throughout app/api/v1/admin.py. A crash
between the two would leave a state change without its audit row; that
window is a single in-process statement and is accepted here rather than
restructuring the shared audit helper.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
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


def _refuse_if_emergency_disabled(action: str) -> None:
    """A state-forward transition (activate / enable automatic maintenance)
    is refused while DERIVED_ACCESS_EMERGENCY_DISABLE is set. The env var
    already neutralises every effective gate, but this stops an operator
    from arming a config that would spring live the instant the override
    is cleared, with no second confirmation. Reconcile / pause / emergency
    rollback stay available."""
    if get_settings().derived_access_emergency_disable:
        raise DerivedAccessTransitionError(
            f"Cannot {action} while DERIVED_ACCESS_EMERGENCY_DISABLE is set. "
            "Clear that environment override first."
        )


__all__ = [
    "DerivedAccessTransitionError",
    "activate",
    "emergency_rollback",
    "pause",
    "preview",
    "reconcile_all_users",
    "set_auto_maintenance",
]

# Keys in FullReconcileResult.as_step_result() whose values are lists of
# identity strings (normalised emails). These are fine to return to a
# Portal Admin transiently, but must NOT be persisted into the
# derived_access_config row - the model contract is "aggregate counts
# only, never employee/user identifiers". _stored_reconcile_summary
# collapses each to its length before the row is written.
_IDENTITY_LIST_KEYS = (
    "ambiguous_identities_skipped",
    "binding_mismatch_identities_skipped",
    "malformed_source_identities_skipped",
    "unmatched_source_identities",
    "quarantined_identities",
    "errors",
)


def _stored_reconcile_summary(step_result: dict) -> dict:
    """Counts-only copy of a reconcile step result, safe to persist in the
    config row (no identity strings)."""
    stored = dict(step_result)
    for key in _IDENTITY_LIST_KEYS:
        value = stored.get(key)
        if isinstance(value, list):
            stored[f"{key}_count"] = len(value)
            stored.pop(key)
    return stored


def preview(db: Session) -> dict:
    """Zero-write diagnostic: aggregate proposed Business Partner / Client
    Manager grants, revocations, ambiguous/unmatched/malformed identities.
    Never touches the config row and never leaves anything committed.

    reconcile_all(dry_run=True) already performs no writes (every db.add /
    flush / status change inside it is guarded by `if not dry_run` - that
    is the real guarantee). The whole read is additionally wrapped in a
    SAVEPOINT that is rolled back unconditionally: a backstop that undoes
    any accidental *uncommitted* write a future reconcile change might
    add, without a session-wide db.rollback() that would detach unrelated
    objects on a shared request session. (A stray db.commit() inside
    reconcile_all would still escape - the `if not dry_run` guards remain
    the thing that must hold.)
    """
    nested = db.begin_nested()
    try:
        result: FullReconcileResult = reconcile_all(db, dry_run=True)
        return result.as_step_result(dry_run=True)
    finally:
        if nested.is_active:
            nested.rollback()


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
    row.last_reconcile_result = _stored_reconcile_summary(step_result)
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
    successful full reconciliation (phase != NEW), and refused while the
    emergency disable override is set."""
    _refuse_if_emergency_disabled("activate derived access")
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
    re-reconcile is required.

    Pausing also clears auto_maintenance_enabled, so the row never sits in
    PAUSED-with-maintenance-on (which would silently re-arm automatic
    login/sync reconciliation the moment Activate is pressed again). This
    keeps pause and emergency_rollback consistent, and makes "Automatic
    maintenance" a deliberate step the admin re-performs after every
    reactivation - matching how the guided workflow presents it.
    """
    row = get_or_create_config(db)
    previous_phase = row.phase
    previous_auto = row.auto_maintenance_enabled
    if row.phase != PHASE_ACTIVE:
        return row
    row.phase = PHASE_PAUSED
    row.auto_maintenance_enabled = False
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
        details={
            "previous_phase": previous_phase,
            "new_phase": row.phase,
            "previous_auto_maintenance_enabled": previous_auto,
        },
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
    if enabled:
        _refuse_if_emergency_disabled("enable automatic maintenance")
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
