"""
End-to-end: when a derived_access_config row is present it - not the
DERIVED_ACCESS_* deployment settings - is what compute_scope() honours on
the request hot path. The legacy settings only apply when no row exists.
"""
import uuid
from datetime import UTC, datetime

from app.core.config import Settings
from app.models.derived_access import (
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
)
from app.models.derived_access_config import (
    PHASE_ACTIVE,
    PHASE_PAUSED,
    PHASE_RECONCILED,
    DerivedAccessConfig,
)
from app.models.employee import Employee
from app.models.user import User
from app.services.derived_access_workflow import activate, pause
from app.services.scope import compute_scope


def _settings(**over) -> Settings:
    base = dict(environment="test", database_url="sqlite:///:memory:")
    base.update(over)
    return Settings(**base)


def _user_with_bp_grant(db):
    user = User(entra_object_id="uc1", email="uc1@x.com", email_normalized="uc1@x.com")
    emp = Employee(bamboo_employee_id="ec1", display_name="R", first_name="R", last_name="R", status="Active")
    db.add_all([user, emp])
    db.flush()
    db.add(
        DerivedAccessGrant(
            user_id=user.id,
            entra_object_id="uc1",
            kind=KIND_BUSINESS_PARTNER,
            employee_id=emp.id,
            status=GRANT_ACTIVE,
            source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{user.id}:{emp.id}",
            first_derived_at=datetime.now(UTC),
            last_verified_at=datetime.now(UTC),
        )
    )
    db.commit()
    return user, emp


def test_active_row_enables_derived_scope_despite_setting_off(db_session):
    user, emp = _user_with_bp_grant(db_session)
    db_session.add(DerivedAccessConfig(id="singleton", phase=PHASE_ACTIVE, auto_maintenance_enabled=False))
    db_session.commit()

    scope = compute_scope(db_session, user, settings=_settings(derived_access_read_enabled=False))
    assert scope.visible_employee_ids == {emp.id}
    assert scope.derived_business_partner is True


def test_paused_row_disables_derived_scope_despite_setting_on(db_session):
    user, _emp = _user_with_bp_grant(db_session)
    db_session.add(DerivedAccessConfig(id="singleton", phase=PHASE_PAUSED, auto_maintenance_enabled=True))
    db_session.commit()

    scope = compute_scope(db_session, user, settings=_settings(derived_access_read_enabled=True))
    assert scope.visible_employee_ids == set()
    assert scope.derived_business_partner is False


def test_no_row_falls_back_to_setting(db_session):
    user, emp = _user_with_bp_grant(db_session)
    assert db_session.query(DerivedAccessConfig).count() == 0

    on = compute_scope(db_session, user, settings=_settings(derived_access_read_enabled=True))
    assert on.visible_employee_ids == {emp.id}

    off = compute_scope(db_session, user, settings=_settings(derived_access_read_enabled=False))
    assert off.visible_employee_ids == set()


def test_emergency_disable_beats_an_active_row_on_the_hot_path(db_session):
    user, _emp = _user_with_bp_grant(db_session)
    db_session.add(DerivedAccessConfig(id="singleton", phase=PHASE_ACTIVE, auto_maintenance_enabled=True))
    db_session.commit()

    settings = _settings(derived_access_read_enabled=True, derived_access_emergency_disable=True)
    scope = compute_scope(db_session, user, settings=settings)
    assert scope.visible_employee_ids == set()


def test_pause_then_reactivate_restores_scope_without_a_reconcile(db_session):
    """The grant is materialised once; pausing hides it from compute_scope
    and reactivating brings it back with NO reconcile in between - the
    grant row is never touched by pause/activate."""
    user, emp = _user_with_bp_grant(db_session)
    # simulate a prior successful "Reconcile all users"
    db_session.add(DerivedAccessConfig(id="singleton", phase=PHASE_RECONCILED, auto_maintenance_enabled=False))
    db_session.commit()
    actor = uuid.uuid4()

    activate(db_session, actor_user_id=actor)
    assert compute_scope(db_session, user, settings=_settings()).visible_employee_ids == {emp.id}

    pause(db_session, actor_user_id=actor)
    assert compute_scope(db_session, user, settings=_settings()).visible_employee_ids == set()

    activate(db_session, actor_user_id=actor)  # no reconcile between pause and here
    assert compute_scope(db_session, user, settings=_settings()).visible_employee_ids == {emp.id}
