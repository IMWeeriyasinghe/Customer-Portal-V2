"""
app/services/derived_access_config.py - the precedence resolver that every
derived-access gate now reads through.

Precedence, strongest first:
  1. DERIVED_ACCESS_EMERGENCY_DISABLE env var - always wins, a DB row can
     never re-enable derived access while it is set.
  2. the derived_access_config database row, if one exists.
  3. the legacy DERIVED_ACCESS_* deployment-default settings - only when no
     row exists yet (an un-migrated database, or a unit test that builds
     its own schema without running migrations).
"""
import sqlalchemy as sa

from app.core.config import Settings
from app.models.derived_access_config import (
    PHASE_ACTIVE,
    PHASE_NEW,
    PHASE_PAUSED,
    PHASE_RECONCILED,
    DerivedAccessConfig,
)
from app.services.derived_access_config import (
    DISPLAY_ACTIVE,
    DISPLAY_ERROR,
    DISPLAY_PAUSED,
    DISPLAY_RECONCILIATION_REQUIRED,
    get_display_state,
    get_or_create_config,
    resolve_effective_config,
)


def _settings(**over) -> Settings:
    base = dict(environment="test", database_url="sqlite:///:memory:")
    base.update(over)
    return Settings(**base)


def _row(db, *, phase, auto=False):
    row = DerivedAccessConfig(id="singleton", phase=phase, auto_maintenance_enabled=auto)
    db.add(row)
    db.commit()
    return row


# --------------------------------------------------------------------------
# No row -> fall back to the deployment-default settings
# --------------------------------------------------------------------------


def test_no_row_all_flags_off_is_fully_inert(db_session):
    eff = resolve_effective_config(db_session, _settings())
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (False, False, False)
    assert eff.source == "deployment_default"
    assert eff.phase == PHASE_NEW


def test_no_row_all_flags_on_matches_legacy_behaviour(db_session):
    eff = resolve_effective_config(
        db_session,
        _settings(
            derived_access_read_enabled=True,
            derived_access_sync_reconcile_enabled=True,
            derived_access_login_reconcile_enabled=True,
        ),
    )
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (True, True, True)
    assert eff.source == "deployment_default"
    assert eff.phase == PHASE_ACTIVE


def test_no_row_read_only_flag_is_honoured_independently(db_session):
    eff = resolve_effective_config(db_session, _settings(derived_access_read_enabled=True))
    assert eff.read_enabled is True
    assert eff.sync_reconcile_enabled is False
    assert eff.login_reconcile_enabled is False
    assert eff.source == "deployment_default"


def test_no_row_keeps_the_three_legacy_flags_independent(db_session):
    # Pre-feature behaviour: the sync-reconcile stage has always been
    # gated separately from read. With no row, that independence is
    # preserved verbatim - only the cosmetic phase/auto fields are a
    # best-effort projection (they may look inconsistent for a mixed set,
    # which is documented and transient until the migration runs).
    eff = resolve_effective_config(
        db_session,
        _settings(
            derived_access_read_enabled=False,
            derived_access_sync_reconcile_enabled=True,
            derived_access_login_reconcile_enabled=False,
        ),
    )
    assert eff.read_enabled is False
    assert eff.sync_reconcile_enabled is True
    assert eff.login_reconcile_enabled is False
    assert eff.source == "deployment_default"


# --------------------------------------------------------------------------
# A row is authoritative and overrides the settings entirely
# --------------------------------------------------------------------------


def test_row_new_forces_everything_off_even_with_flags_on(db_session):
    _row(db_session, phase=PHASE_NEW)
    eff = resolve_effective_config(
        db_session,
        _settings(
            derived_access_read_enabled=True,
            derived_access_sync_reconcile_enabled=True,
            derived_access_login_reconcile_enabled=True,
        ),
    )
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (False, False, False)
    assert eff.source == "database"


def test_row_reconciled_is_still_off_until_activated(db_session):
    _row(db_session, phase=PHASE_RECONCILED)
    eff = resolve_effective_config(
        db_session,
        _settings(
            derived_access_read_enabled=True,
            derived_access_sync_reconcile_enabled=True,
            derived_access_login_reconcile_enabled=True,
        ),
    )
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (False, False, False)
    assert eff.source == "database"
    assert eff.phase == PHASE_RECONCILED
    assert eff.auto_maintenance_enabled is False


def test_row_active_without_auto_reads_but_does_not_auto_maintain(db_session):
    _row(db_session, phase=PHASE_ACTIVE, auto=False)
    eff = resolve_effective_config(db_session, _settings())
    assert eff.read_enabled is True
    assert eff.sync_reconcile_enabled is False
    assert eff.login_reconcile_enabled is False
    assert eff.source == "database"
    assert eff.phase == PHASE_ACTIVE
    assert eff.auto_maintenance_enabled is False


def test_row_active_with_auto_enables_all_three(db_session):
    _row(db_session, phase=PHASE_ACTIVE, auto=True)
    eff = resolve_effective_config(db_session, _settings())
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (True, True, True)
    assert eff.source == "database"
    assert eff.auto_maintenance_enabled is True


def test_row_paused_forces_everything_off(db_session):
    _row(db_session, phase=PHASE_PAUSED, auto=True)
    eff = resolve_effective_config(db_session, _settings(derived_access_read_enabled=True))
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (False, False, False)
    assert eff.source == "database"


# --------------------------------------------------------------------------
# Emergency override beats everything
# --------------------------------------------------------------------------


def test_emergency_disable_overrides_an_active_row(db_session):
    _row(db_session, phase=PHASE_ACTIVE, auto=True)
    eff = resolve_effective_config(db_session, _settings(derived_access_emergency_disable=True))
    assert (eff.read_enabled, eff.sync_reconcile_enabled, eff.login_reconcile_enabled) == (False, False, False)
    assert eff.source == "emergency_override"
    assert get_display_state(eff) == DISPLAY_PAUSED


def test_emergency_disable_overrides_deployment_default_flags(db_session):
    eff = resolve_effective_config(
        db_session,
        _settings(derived_access_read_enabled=True, derived_access_emergency_disable=True),
    )
    assert eff.read_enabled is False
    assert eff.source == "emergency_override"


# --------------------------------------------------------------------------
# get_or_create_config + display state
# --------------------------------------------------------------------------


def test_get_or_create_config_seeds_a_new_singleton(db_session):
    row = get_or_create_config(db_session)
    assert row.id == "singleton"
    assert row.phase == PHASE_NEW
    assert row.auto_maintenance_enabled is False
    # idempotent - same row, not a second one
    again = get_or_create_config(db_session)
    assert again.id == row.id
    assert db_session.query(DerivedAccessConfig).count() == 1


def test_missing_table_degrades_to_deployment_default(db_session):
    # New code live before migration c4d6e8a0b2f3 has run: the query
    # raises, and the resolver must fall back to the env-var settings
    # rather than 500 the request.
    db_session.execute(sa.text("DROP TABLE derived_access_config"))
    db_session.commit()
    eff = resolve_effective_config(db_session, _settings(derived_access_read_enabled=True))
    assert eff.read_enabled is True
    assert eff.source == "deployment_default"


def test_display_state_labels(db_session):
    assert get_display_state(resolve_effective_config(db_session, _settings())) == DISPLAY_RECONCILIATION_REQUIRED
    _row(db_session, phase=PHASE_ACTIVE, auto=True)
    assert get_display_state(resolve_effective_config(db_session, _settings())) == DISPLAY_ACTIVE
    db_session.query(DerivedAccessConfig).update({"phase": PHASE_PAUSED})
    db_session.commit()
    assert get_display_state(resolve_effective_config(db_session, _settings())) == DISPLAY_PAUSED


def test_display_state_reconciled_row_is_reconciliation_required(db_session):
    _row(db_session, phase=PHASE_RECONCILED)
    eff = resolve_effective_config(db_session, _settings())
    assert get_display_state(eff) == DISPLAY_RECONCILIATION_REQUIRED


def test_display_state_unrecognised_phase_is_error(db_session):
    _row(db_session, phase="BOGUS_PHASE")
    eff = resolve_effective_config(db_session, _settings())
    assert get_display_state(eff) == DISPLAY_ERROR
