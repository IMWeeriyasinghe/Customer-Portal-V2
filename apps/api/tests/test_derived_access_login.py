"""
Login-path behaviour for derived access + pre-assignment provenance.

Real signed tokens through get_current_user (mirrors
tests/test_get_current_user.py's harness), so the throttled narrow
reconcile in app/api/deps.py is genuinely exercised.
"""
import time

import pytest
from jose import jwk, jwt

from app.api.deps import get_current_user
from app.core.config import Settings
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.derived_access import GRANT_ACTIVE, DerivedAccessGrant
from app.models.employee import Employee
from app.models.preassignment import (
    STATUS_APPROVED,
    STATUS_CONVERTED,
    STATUS_PENDING,
    PortalPreassignment,
)
from app.models.user import User

TENANT_ID = "22222222-2222-2222-2222-222222222222"
AUDIENCE = "api://49f510b9-87b1-4af6-bacf-2fef776affb6"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"
REQUIRED_SCOPE = "access_as_user"
KEY_ID = "test-key-1"


@pytest.fixture(autouse=True)
def _derived_access_flags_on(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("DERIVED_ACCESS_READ_ENABLED", "true")
    monkeypatch.setenv("DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED", "true")
    monkeypatch.setenv("DERIVED_ACCESS_SYNC_RECONCILE_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _settings(**overrides) -> Settings:
    base = dict(
        environment="test",
        entra_tenant_id=TENANT_ID,
        entra_api_audience=AUDIENCE,
        entra_allowed_issuers=ISSUER,
        entra_required_scope=REQUIRED_SCOPE,
        database_url="sqlite:///:memory:",
        derived_access_read_enabled=True,
        derived_access_login_reconcile_enabled=True,
        derived_access_sync_reconcile_enabled=True,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture()
def rsa_keypair():
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = jwk.construct(private_key.public_key(), algorithm="RS256").to_dict()
    public_jwk["kid"] = KEY_ID
    public_jwk["use"] = "sig"
    return private_key, {"keys": [public_jwk]}


@pytest.fixture(autouse=True)
def _patch_jwks(monkeypatch, rsa_keypair):
    from app.core import security

    _, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)


def _sign(private_key, claims: dict) -> str:
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": KEY_ID})


def _claims(**overrides) -> dict:
    now = int(time.time())
    base = {
        "iss": ISSUER, "aud": AUDIENCE, "oid": "11111111-aaaa-bbbb-cccc-111111111111",
        "preferred_username": "person@dijitalteam.example", "name": "A Person",
        "exp": now + 3600, "nbf": now - 60, "iat": now, "scp": REQUIRED_SCOPE,
    }
    base.update(overrides)
    return base


def _login(db, private_key, **claim_overrides):
    token = _sign(private_key, _claims(**claim_overrides))
    return get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db, settings=_settings()
    )


def _active_grants(db, user_id):
    return (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.user_id == user_id, DerivedAccessGrant.status == GRANT_ACTIVE)
        .all()
    )


# --------------------------------------------------------------------------


def test_new_user_with_no_relationship_gets_no_derived_access(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    user = _login(db_session, private_key, oid="orphan-oid", preferred_username="orphan@dijitalteam.example")
    assert _active_grants(db_session, user.id) == []
    assert user.derived_access_reconciled_at is not None  # throttle recorded


def test_new_business_partner_gets_employee_scope_on_first_login(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    report = Employee(
        bamboo_employee_id="e1", display_name="Report", first_name="R", last_name="One",
        manager_email="mgr@dijitalteam.example", status="Active",
    )
    db_session.add(report)
    db_session.commit()

    user = _login(db_session, private_key, oid="mgr-oid", preferred_username="mgr@dijitalteam.example")

    grants = _active_grants(db_session, user.id)
    assert len(grants) == 1
    assert grants[0].kind == "BUSINESS_PARTNER"
    assert grants[0].employee_id == report.id
    # no wait for the 6-hourly sync - it happened on THIS login
    assert (
        db_session.query(AuditEvent).filter(AuditEvent.action == "derived_access.create").count() == 1
    )


def test_new_client_manager_gets_team_scope_on_first_login(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
    from app.models.employee import EmployeeClientAssignment

    client = Client(name="ABC", name_normalized="abc", source_key="abc")
    db_session.add(client)
    db_session.flush()
    emp = Employee(bamboo_employee_id="e2", display_name="Staffer", first_name="S", last_name="T", status="Active")
    db_session.add(emp)
    db_session.flush()
    eca = EmployeeClientAssignment(employee_id=emp.id, client_id=client.id, source_key="k", status="CURRENT")
    db_session.add(eca)
    db_session.flush()
    from datetime import UTC, datetime

    now = datetime(2026, 8, 28, tzinfo=UTC)
    cm = ClientManager(
        client_id=client.id, manager_name="M", manager_email="mgr@dijitalteam.example",
        manager_email_normalized="mgr@dijitalteam.example", source_key=f"cd:{client.id}:mgr",
        is_active=True, first_seen_at=now, last_seen_at=now, last_synced_at=now,
    )
    db_session.add(cm)
    db_session.flush()
    db_session.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id, client_manager_id=cm.id, source_key=f"{eca.id}:{cm.id}",
            is_current=True, first_seen_at=now, last_seen_at=now,
        )
    )
    db_session.commit()

    user = _login(db_session, private_key, oid="cm-oid", preferred_username="mgr@dijitalteam.example")
    grants = _active_grants(db_session, user.id)
    assert len(grants) == 1
    assert grants[0].kind == "CLIENT_MANAGER"
    assert grants[0].manager_scope == "TEAM_SCOPED"
    assert grants[0].client_id == client.id


def test_existing_user_picks_up_a_preassignment_created_after_first_registration(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    client = Client(name="ABC", name_normalized="abc", source_key="abc", is_active=True)
    db_session.add(client)
    db_session.commit()

    # 1st login: no pre-assignment yet -> no client relationship
    user = _login(db_session, private_key, oid="late-oid", preferred_username="late@dijitalteam.example")
    from app.models.assignment import UserClientAssignment

    assert db_session.query(UserClientAssignment).filter_by(user_id=user.id).count() == 0

    # admin creates a pre-assignment afterwards
    db_session.add(
        PortalPreassignment(
            email="late@dijitalteam.example", email_normalized="late@dijitalteam.example",
            intended_role="CLIENT_USER", client_id_hint=str(client.id), status=STATUS_APPROVED,
        )
    )
    db_session.commit()

    # 2nd login: it converts now (not ignored)
    user2 = _login(db_session, private_key, oid="late-oid", preferred_username="late@dijitalteam.example")
    row = db_session.query(PortalPreassignment).one()
    assert row.status == STATUS_CONVERTED
    assert row.converted_user_id == user2.id
    assert row.converted_at is not None
    assert (
        db_session.query(UserClientAssignment)
        .filter_by(user_id=user2.id, assignment_type="CLIENT_USER")
        .count()
        == 1
    )
    assert db_session.query(AuditEvent).filter(AuditEvent.action == "preassignment.convert").count() == 1


def test_a_converted_preassignment_is_not_converted_again(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    db_session.add(
        PortalPreassignment(
            email="admin2@dijitalteam.example", email_normalized="admin2@dijitalteam.example",
            intended_role="PORTAL_ADMIN", status=STATUS_PENDING,
        )
    )
    db_session.commit()

    user = _login(db_session, private_key, oid="a2-oid", preferred_username="admin2@dijitalteam.example")
    assert user.is_portal_admin is True
    row = db_session.query(PortalPreassignment).one()
    assert row.status == STATUS_CONVERTED

    # an admin later revokes the flag directly; a subsequent login must NOT
    # re-promote from the already-converted row
    user.is_portal_admin = False
    db_session.commit()
    user2 = _login(db_session, private_key, oid="a2-oid", preferred_username="admin2@dijitalteam.example")
    assert user2.is_portal_admin is False
    assert db_session.query(AuditEvent).filter(AuditEvent.action == "preassignment.convert").count() == 1


def test_recon_does_not_write_or_re_audit_on_a_no_change_repeat_login(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    report = Employee(
        bamboo_employee_id="e9", display_name="Report", first_name="R", last_name="Nine",
        manager_email="q@dijitalteam.example", status="Active",
    )
    db_session.add(report)
    db_session.commit()

    _login(db_session, private_key, oid="q-oid", preferred_username="q@dijitalteam.example")
    grants_after_first = {g.id for g in db_session.query(DerivedAccessGrant).all()}
    audit_after_first = db_session.query(AuditEvent).count()
    reconciled_at_first = (
        db_session.query(User).filter_by(entra_object_id="q-oid").one().derived_access_reconciled_at
    )

    # immediate repeat login - throttle should short-circuit (well within
    # DERIVED_ACCESS_STALE_AFTER, no email change, pre-assignment already
    # consumed)
    _login(db_session, private_key, oid="q-oid", preferred_username="q@dijitalteam.example")

    assert {g.id for g in db_session.query(DerivedAccessGrant).all()} == grants_after_first
    assert db_session.query(AuditEvent).count() == audit_after_first
    assert (
        db_session.query(User).filter_by(entra_object_id="q-oid").one().derived_access_reconciled_at
        == reconciled_at_first
    )


def test_inactive_user_is_rejected_before_any_reconcile(db_session, rsa_keypair):
    from fastapi import HTTPException

    private_key, _ = rsa_keypair
    db_session.add(
        User(
            entra_object_id="off-oid", email="off@dijitalteam.example",
            email_normalized="off@dijitalteam.example", is_active=False,
        )
    )
    db_session.commit()
    with pytest.raises(HTTPException) as exc:
        _login(db_session, private_key, oid="off-oid", preferred_username="off@dijitalteam.example")
    assert exc.value.status_code == 401
