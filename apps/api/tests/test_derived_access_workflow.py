"""
app/services/derived_access_workflow.py - the guided workflow's
state-changing actions and their backend-enforced ordering:

    Preview -> Reconcile all users -> (Review) -> Activate -> Automatic maintenance

The order is enforced here, in the service layer, not only in the UI:
Activate before a successful reconcile, or Automatic maintenance before
Activate, both raise DerivedAccessTransitionError (an API endpoint turns
that into 403).
"""
import uuid

import pytest

from app.models.audit import AuditEvent
from app.models.derived_access_config import (
    PHASE_ACTIVE,
    PHASE_NEW,
    PHASE_PAUSED,
    PHASE_RECONCILED,
    DerivedAccessConfig,
)
from app.services.derived_access_config import DerivedAccessTransitionError, get_or_create_config
from app.services.derived_access_workflow import (
    _stored_reconcile_summary,
    activate,
    emergency_rollback,
    pause,
    preview,
    reconcile_all_users,
    set_auto_maintenance,
)

ACTOR = uuid.uuid4()


def _actions(db):
    return sorted(a.action for a in db.query(AuditEvent).all())


# --------------------------------------------------------------------------
# Preview - read-only, never persists
# --------------------------------------------------------------------------


def test_preview_writes_nothing(db_session):
    result = preview(db_session)
    assert result["status"] == "dry_run"
    assert db_session.query(DerivedAccessConfig).count() == 0
    assert db_session.query(AuditEvent).count() == 0


# --------------------------------------------------------------------------
# Reconcile all users - the NEW -> RECONCILED transition
# --------------------------------------------------------------------------


def test_reconcile_all_moves_new_to_reconciled_and_records_metadata(db_session):
    result = reconcile_all_users(db_session, actor_user_id=ACTOR)
    row = get_or_create_config(db_session)
    assert row.phase == PHASE_RECONCILED
    assert row.last_reconcile_at is not None
    assert row.last_reconcile_actor_id == ACTOR
    assert row.last_reconcile_result["status"] == "applied"
    assert result["status"] == "applied"
    assert "derived_access_config.reconcile_all" in _actions(db_session)


def test_reconcile_all_while_active_does_not_change_phase(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    assert get_or_create_config(db_session).phase == PHASE_ACTIVE


def test_stored_reconcile_summary_drops_identity_lists():
    step_result = {
        "status": "applied",
        "users_reconciled": 3,
        "created": 1,
        "revoked": 0,
        "ambiguous_identities_skipped": ["a@x.com", "b@x.com"],
        "unmatched_source_identities": ["c@x.com"],
        "quarantined_identities": [],
        "errors": ["boom"],
    }
    stored = _stored_reconcile_summary(step_result)
    # no identity-bearing list survives
    assert "ambiguous_identities_skipped" not in stored
    assert "unmatched_source_identities" not in stored
    assert "errors" not in stored
    # counts are kept
    assert stored["ambiguous_identities_skipped_count"] == 2
    assert stored["unmatched_source_identities_count"] == 1
    assert stored["quarantined_identities_count"] == 0
    assert stored["errors_count"] == 1
    # scalar fields untouched
    assert stored["users_reconciled"] == 3
    assert stored["created"] == 1


def test_reconcile_all_persists_only_counts_in_the_row(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    stored = get_or_create_config(db_session).last_reconcile_result
    for key in (
        "ambiguous_identities_skipped",
        "unmatched_source_identities",
        "quarantined_identities",
        "malformed_source_identities_skipped",
        "errors",
    ):
        assert key not in stored, f"{key} (identity strings) must not be persisted"


# --------------------------------------------------------------------------
# Activate - blocked until a successful reconcile
# --------------------------------------------------------------------------


def test_activate_before_reconcile_is_rejected(db_session):
    with pytest.raises(DerivedAccessTransitionError):
        activate(db_session, actor_user_id=ACTOR)
    # nothing activated
    assert get_or_create_config(db_session).phase == PHASE_NEW


def test_activate_after_reconcile_succeeds_and_audits(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    row = activate(db_session, actor_user_id=ACTOR)
    assert row.phase == PHASE_ACTIVE
    assert "derived_access_config.activate" in _actions(db_session)


def test_activate_is_idempotent(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    assert _actions(db_session).count("derived_access_config.activate") == 1


# --------------------------------------------------------------------------
# Automatic maintenance - only while Active
# --------------------------------------------------------------------------


def test_enable_auto_maintenance_before_activate_is_rejected(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    with pytest.raises(DerivedAccessTransitionError):
        set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)
    assert get_or_create_config(db_session).auto_maintenance_enabled is False


def test_enable_auto_maintenance_after_activate_succeeds(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    row = set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)
    assert row.auto_maintenance_enabled is True
    assert "derived_access_config.auto_maintenance_enabled" in _actions(db_session)


def test_disable_auto_maintenance_is_always_allowed(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)
    row = set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=False)
    assert row.auto_maintenance_enabled is False


def test_set_auto_maintenance_is_a_noop_when_unchanged(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)
    before = len(_actions(db_session))
    set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)  # already on
    assert len(_actions(db_session)) == before


# --------------------------------------------------------------------------
# Pause / re-activate - grants are preserved, no re-reconcile needed
# --------------------------------------------------------------------------


def test_pause_then_reactivate_without_reconcile(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    paused = pause(db_session, actor_user_id=ACTOR)
    assert paused.phase == PHASE_PAUSED
    reactivated = activate(db_session, actor_user_id=ACTOR)
    assert reactivated.phase == PHASE_ACTIVE
    assert "derived_access_config.pause" in _actions(db_session)


def test_pause_clears_auto_maintenance_and_reactivate_does_not_restore_it(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)

    paused = pause(db_session, actor_user_id=ACTOR)
    assert paused.phase == PHASE_PAUSED
    assert paused.auto_maintenance_enabled is False  # cleared by pause

    reactivated = activate(db_session, actor_user_id=ACTOR)
    assert reactivated.phase == PHASE_ACTIVE
    # Automatic maintenance is a deliberate post-Activate step every time -
    # it is NOT silently re-armed by reactivating.
    assert reactivated.auto_maintenance_enabled is False


def test_pause_when_not_active_is_a_noop(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    pause(db_session, actor_user_id=ACTOR)
    assert get_or_create_config(db_session).phase == PHASE_RECONCILED
    assert "derived_access_config.pause" not in _actions(db_session)


def test_reconcile_all_while_paused_keeps_paused(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    pause(db_session, actor_user_id=ACTOR)
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    assert get_or_create_config(db_session).phase == PHASE_PAUSED


def test_reconcile_all_while_reconciled_keeps_reconciled(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    assert get_or_create_config(db_session).phase == PHASE_RECONCILED


# --------------------------------------------------------------------------
# Emergency rollback - from any phase, idempotent
# --------------------------------------------------------------------------


def test_emergency_rollback_pauses_and_disables_auto(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)
    row = emergency_rollback(db_session, actor_user_id=ACTOR)
    assert row.phase == PHASE_PAUSED
    assert row.auto_maintenance_enabled is False
    assert "derived_access_config.emergency_rollback" in _actions(db_session)


def test_emergency_rollback_is_idempotent(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    emergency_rollback(db_session, actor_user_id=ACTOR)
    emergency_rollback(db_session, actor_user_id=ACTOR)
    assert _actions(db_session).count("derived_access_config.emergency_rollback") == 1


def test_emergency_rollback_from_new_is_a_silent_noop(db_session):
    row = emergency_rollback(db_session, actor_user_id=ACTOR)
    assert row.phase == PHASE_NEW
    assert row.auto_maintenance_enabled is False
    assert "derived_access_config.emergency_rollback" not in _actions(db_session)


def test_emergency_rollback_from_reconciled_is_a_silent_noop(db_session):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    row = emergency_rollback(db_session, actor_user_id=ACTOR)
    assert row.phase == PHASE_RECONCILED
    assert "derived_access_config.emergency_rollback" not in _actions(db_session)


# --------------------------------------------------------------------------
# Emergency disable env override refuses state-forward transitions
# --------------------------------------------------------------------------


def _emergency_settings():
    from app.core.config import Settings

    return Settings(
        environment="test", database_url="sqlite:///:memory:", derived_access_emergency_disable=True
    )


def test_activate_is_refused_while_emergency_disabled(db_session, monkeypatch):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    monkeypatch.setattr(
        "app.services.derived_access_workflow.get_settings", _emergency_settings
    )
    with pytest.raises(DerivedAccessTransitionError):
        activate(db_session, actor_user_id=ACTOR)
    assert get_or_create_config(db_session).phase == PHASE_RECONCILED


def test_enable_auto_maintenance_is_refused_while_emergency_disabled(db_session, monkeypatch):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    monkeypatch.setattr(
        "app.services.derived_access_workflow.get_settings", _emergency_settings
    )
    with pytest.raises(DerivedAccessTransitionError):
        set_auto_maintenance(db_session, actor_user_id=ACTOR, enabled=True)


def test_pause_and_rollback_still_work_while_emergency_disabled(db_session, monkeypatch):
    reconcile_all_users(db_session, actor_user_id=ACTOR)
    activate(db_session, actor_user_id=ACTOR)
    monkeypatch.setattr(
        "app.services.derived_access_workflow.get_settings", _emergency_settings
    )
    paused = pause(db_session, actor_user_id=ACTOR)
    assert paused.phase == PHASE_PAUSED
    rolled = emergency_rollback(db_session, actor_user_id=ACTOR)
    assert rolled.phase == PHASE_PAUSED
