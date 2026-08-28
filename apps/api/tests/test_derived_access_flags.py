"""
Kill switches: DERIVED_ACCESS_READ_ENABLED / _LOGIN_RECONCILE_ENABLED /
_SYNC_RECONCILE_ENABLED all default OFF and each is independently
enforced. Proves a deployment is behaviourally inert with the flags off.
"""
import time
from datetime import UTC, date, datetime

import pytest
from jose import jwk, jwt

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.derived_access import (
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
)
from app.models.employee import Employee
from app.models.user import User
from app.services.scope import compute_scope
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync

TENANT_ID = "22222222-2222-2222-2222-222222222222"
AUDIENCE = "api://x"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"
KEY_ID = "test-key-1"


# --------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------


def test_all_three_flags_default_off():
    s = Settings(environment="test", database_url="sqlite:///:memory:")
    assert s.derived_access_read_enabled is False
    assert s.derived_access_login_reconcile_enabled is False
    assert s.derived_access_sync_reconcile_enabled is False


def test_flags_are_not_inherited_from_sync_writes():
    s = Settings(
        environment="test",
        database_url="sqlite:///:memory:",
        enable_bamboo_sync_writes=True,
        bamboo_sync_scheduler_enabled=True,
    )
    assert s.derived_access_read_enabled is False
    assert s.derived_access_login_reconcile_enabled is False
    assert s.derived_access_sync_reconcile_enabled is False


def test_public_config_exposes_the_flags(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    get_settings.cache_clear()
    try:
        body = TestClient(app).get("/api/v1/config").json()
    finally:
        get_settings.cache_clear()
    assert body["derived_access_read_enabled"] is False
    assert body["derived_access_login_reconcile_enabled"] is False
    assert body["derived_access_sync_reconcile_enabled"] is False


# --------------------------------------------------------------------------
# READ flag: compute_scope ignores derived grants when off
# --------------------------------------------------------------------------


def _bp_grant(db, user, employee):
    db.add(
        DerivedAccessGrant(
            user_id=user.id, entra_object_id=user.entra_object_id or "", kind=KIND_BUSINESS_PARTNER,
            employee_id=employee.id, status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{user.id}:{employee.id}", first_derived_at=datetime.now(UTC),
            last_verified_at=datetime.now(UTC),
        )
    )
    db.commit()


def test_read_disabled_makes_compute_scope_ignore_derived_grants(db_session):
    user = User(entra_object_id="u1", email="u1@x.com", email_normalized="u1@x.com")
    emp = Employee(bamboo_employee_id="e1", display_name="R", first_name="R", last_name="R", status="Active")
    db_session.add_all([user, emp])
    db_session.flush()
    _bp_grant(db_session, user, emp)

    off = Settings(environment="test", database_url="sqlite:///:memory:", derived_access_read_enabled=False)
    on = Settings(environment="test", database_url="sqlite:///:memory:", derived_access_read_enabled=True)

    scope_off = compute_scope(db_session, user, settings=off)
    assert scope_off.visible_employee_ids == set()
    assert scope_off.derived_business_partner is False

    scope_on = compute_scope(db_session, user, settings=on)
    assert scope_on.visible_employee_ids == {emp.id}


def test_read_disabled_leaves_direct_grants_working(db_session):
    from app.models.assignment import CLIENT_USER, UserClientAssignment
    from app.models.client import Client
    from app.models.employee import EmployeeClientAssignment

    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    user = User(entra_object_id="u2", email="u2@x.com", email_normalized="u2@x.com")
    emp = Employee(bamboo_employee_id="e2", display_name="S", first_name="S", last_name="S", status="Active")
    db_session.add_all([client, user, emp])
    db_session.flush()
    db_session.add_all([
        UserClientAssignment(user_id=user.id, client_id=client.id, assignment_type=CLIENT_USER),
        EmployeeClientAssignment(employee_id=emp.id, client_id=client.id, source_key="k", status="CURRENT"),
    ])
    db_session.commit()

    off = Settings(environment="test", database_url="sqlite:///:memory:", derived_access_read_enabled=False)
    scope = compute_scope(db_session, user, settings=off)
    assert client.id in scope.visible_client_ids
    assert emp.id in scope.visible_employee_ids


# --------------------------------------------------------------------------
# LOGIN flag: no reconcile on authentication when off
# --------------------------------------------------------------------------


@pytest.fixture()
def rsa_keypair():
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = jwk.construct(key.public_key(), algorithm="RS256").to_dict()
    pub["kid"] = KEY_ID
    pub["use"] = "sig"
    return key, {"keys": [pub]}


@pytest.fixture(autouse=True)
def _patch_jwks(monkeypatch, rsa_keypair):
    from app.core import security

    _, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)


def _login(db, key, settings, **claims):
    now = int(time.time())
    base = {
        "iss": ISSUER, "aud": AUDIENCE, "oid": "oid-flag", "preferred_username": "mgr@x.com",
        "name": "M", "exp": now + 3600, "nbf": now - 60, "iat": now, "scp": "access_as_user",
    }
    base.update(claims)
    token = jwt.encode(base, key, algorithm="RS256", headers={"kid": KEY_ID})
    return get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db, settings=settings)


def _settings(**over):
    base = dict(
        environment="test", entra_tenant_id=TENANT_ID, entra_api_audience=AUDIENCE,
        entra_allowed_issuers=ISSUER, entra_required_scope="access_as_user",
        database_url="sqlite:///:memory:",
    )
    base.update(over)
    return Settings(**base)


def test_login_reconcile_disabled_creates_no_derived_grants(db_session, rsa_keypair):
    key, _ = rsa_keypair
    db_session.add(
        Employee(bamboo_employee_id="e1", display_name="R", first_name="R", last_name="R",
                 manager_email="mgr@x.com", status="Active")
    )
    db_session.commit()

    user = _login(db_session, key, _settings(derived_access_login_reconcile_enabled=False))

    assert db_session.query(DerivedAccessGrant).count() == 0
    # provisioning still happened, pre-assignment path still available
    assert user.email_normalized == "mgr@x.com"


def test_login_reconcile_enabled_does_create_them(db_session, rsa_keypair):
    key, _ = rsa_keypair
    db_session.add(
        Employee(bamboo_employee_id="e1", display_name="R", first_name="R", last_name="R",
                 manager_email="mgr@x.com", status="Active")
    )
    db_session.commit()

    _login(db_session, key, _settings(derived_access_login_reconcile_enabled=True))
    assert db_session.query(DerivedAccessGrant).filter_by(status=GRANT_ACTIVE).count() == 1


# --------------------------------------------------------------------------
# SYNC flag: reconcile stage skipped when off
# --------------------------------------------------------------------------


def _sync_input(**over) -> SyncInput:
    base = dict(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[{
            "bamboo_employee_id": "1", "employee_number": "E1", "first_name": "N", "last_name": "S",
            "display_name": "N S", "status": "Active", "manager_email": "mgr@x.com",
        }],
        assignment_rows=[{
            "employee_bamboo_id": "1", "client_source_key": "acme",
            "source_key": "cd:1:acme", "start_date": date(2024, 1, 1),
        }],
        as_of=date(2026, 8, 18),
    )
    base.update(over)
    return SyncInput(**base)


def test_sync_reconcile_disabled_skips_the_stage(db_session):
    db_session.add(User(entra_object_id="oid", email="mgr@x.com", email_normalized="mgr@x.com"))
    db_session.commit()

    result = run_full_sync(db_session, _sync_input(derived_access_reconcile_enabled=False), mode=MODE_LIVE)

    assert result.step_results["derived_access"] == {"status": "disabled"}
    assert db_session.query(DerivedAccessGrant).count() == 0
    # ordinary sync still ran
    assert result.step_results["employees"]["created"] == 1


def test_sync_reconcile_enabled_runs_the_stage(db_session):
    db_session.add(User(entra_object_id="oid", email="mgr@x.com", email_normalized="mgr@x.com"))
    db_session.commit()

    result = run_full_sync(db_session, _sync_input(derived_access_reconcile_enabled=True), mode=MODE_LIVE)
    assert result.step_results["derived_access"]["status"] == "applied"
    assert db_session.query(DerivedAccessGrant).filter_by(status=GRANT_ACTIVE).count() == 1
