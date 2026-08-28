"""
Identity fail-closed quarantine for derived access.

An identity-sensitive event (verified email changed, duplicate normalized
email, ambiguous identity, Entra binding mismatch) quarantines the user's
derived access: compute_scope() ignores every derived grant for that user
until a clean reconciliation clears it. Direct grants are unaffected. A
transient infrastructure error on an otherwise-stable identity does NOT
quarantine.
"""
import time
import uuid
from datetime import UTC, datetime

import pytest
from jose import jwk, jwt

from app.api.deps import get_current_user
from app.core.config import Settings
from app.models.assignment import CLIENT_USER, UserClientAssignment
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.derived_access import (
    GRANT_ACTIVE,
    GRANT_REVOKED,
    KIND_BUSINESS_PARTNER,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
)
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User
from app.services.derived_access import reconcile_user
from app.services.scope import compute_scope

TENANT_ID = "22222222-2222-2222-2222-222222222222"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"
KEY_ID = "test-key-1"
READ_ON = Settings(environment="test", database_url="sqlite:///:memory:", derived_access_read_enabled=True)


def _u(db, email, oid):
    u = User(entra_object_id=oid, email=email, email_normalized=email.lower())
    db.add(u)
    db.flush()
    return u


def _emp(db, name, manager_email="", status="Active"):
    e = Employee(
        bamboo_employee_id=uuid.uuid4().hex[:8], display_name=name, first_name=name, last_name=name,
        manager_email=manager_email, status=status,
    )
    db.add(e)
    db.flush()
    return e


def _bp_grant(db, user, emp, *, oid=None):
    g = DerivedAccessGrant(
        user_id=user.id, entra_object_id=oid if oid is not None else (user.entra_object_id or ""),
        kind=KIND_BUSINESS_PARTNER, employee_id=emp.id, status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO,
        source_key=f"derived:bp:{user.id}:{emp.id}", first_derived_at=datetime.now(UTC),
        last_verified_at=datetime.now(UTC),
    )
    db.add(g)
    db.flush()
    return g


# --------------------------------------------------------------------------
# reconcile_user quarantine behaviour
# --------------------------------------------------------------------------


def test_ambiguous_identity_quarantines_and_fails_closed(db_session):
    shared = "amb@x.com"
    u1 = _u(db_session, shared, "oid-1")
    _u(db_session, shared, "oid-2")
    emp = _emp(db_session, "Report", manager_email=shared)
    _bp_grant(db_session, u1, emp)
    db_session.commit()

    r = reconcile_user(db_session, u1, now=datetime.now(UTC))
    db_session.commit()

    assert r.status == "skipped_ambiguous_identity"
    assert r.quarantined is True
    assert u1.derived_access_quarantined_at is not None
    assert db_session.query(DerivedAccessGrant).filter_by(user_id=u1.id, status=GRANT_ACTIVE).count() == 0
    # compute_scope refuses derived scope regardless of the READ flag
    assert compute_scope(db_session, u1, settings=READ_ON).visible_employee_ids == set()


def test_blank_email_quarantines(db_session):
    u = User(entra_object_id="blank", email="", email_normalized="")
    db_session.add(u)
    db_session.flush()
    emp = _emp(db_session, "R")
    _bp_grant(db_session, u, emp)
    db_session.commit()

    r = reconcile_user(db_session, u, now=datetime.now(UTC))
    db_session.commit()
    assert r.status == "skipped_blank_email"
    assert u.derived_access_quarantined_at is not None


def test_entra_binding_mismatch_quarantines_immediately(db_session):
    u = _u(db_session, "person@x.com", "current-oid")
    emp = _emp(db_session, "Report", manager_email="person@x.com")
    # a grant bound to a DIFFERENT object id (oid rotation / recycled addr)
    _bp_grant(db_session, u, emp, oid="stale-oid")
    db_session.commit()

    r = reconcile_user(db_session, u, now=datetime.now(UTC))
    db_session.commit()

    assert r.status == "skipped_binding_mismatch"
    assert u.derived_access_quarantined_at is not None
    assert db_session.query(DerivedAccessGrant).filter_by(status=GRANT_ACTIVE).count() == 0


def test_source_removal_soft_revokes_but_does_not_quarantine(db_session):
    u = _u(db_session, "mgr@x.com", "oid")
    emp = _emp(db_session, "Report", manager_email="mgr@x.com")
    db_session.commit()
    reconcile_user(db_session, u, now=datetime.now(UTC))
    db_session.commit()
    assert db_session.query(DerivedAccessGrant).filter_by(status=GRANT_ACTIVE).count() == 1

    emp.manager_email = "someone.else@x.com"  # relationship reassigned at source
    db_session.commit()
    r = reconcile_user(db_session, u, now=datetime.now(UTC))
    db_session.commit()

    assert r.status == "ok"
    assert r.quarantined is False
    assert u.derived_access_quarantined_at is None
    assert db_session.query(DerivedAccessGrant).filter_by(status=GRANT_REVOKED).count() == 1


def test_successful_reconcile_clears_a_prior_quarantine(db_session):
    u = _u(db_session, "mgr@x.com", "oid")
    u.derived_access_quarantined_at = datetime.now(UTC)  # e.g. from an earlier email change
    emp = _emp(db_session, "Report", manager_email="mgr@x.com")
    db_session.commit()

    r = reconcile_user(db_session, u, now=datetime.now(UTC))
    db_session.commit()

    assert r.status == "ok"
    assert u.derived_access_quarantined_at is None
    assert emp.id in compute_scope(db_session, u, settings=READ_ON).visible_employee_ids


def test_new_user_failed_reconcile_yields_no_derived_access(db_session):
    # new user, ambiguous from the start
    shared = "new-amb@x.com"
    _u(db_session, shared, "a")
    fresh = _u(db_session, shared, "b")
    _emp(db_session, "R", manager_email=shared)
    db_session.commit()

    reconcile_user(db_session, fresh, now=datetime.now(UTC))
    db_session.commit()
    assert compute_scope(db_session, fresh, settings=READ_ON).visible_employee_ids == set()
    assert fresh.derived_access_quarantined_at is not None


# --------------------------------------------------------------------------
# quarantine does not touch direct grants
# --------------------------------------------------------------------------


def test_quarantine_leaves_direct_admin_grants_intact(db_session):
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()
    u = _u(db_session, "amb@x.com", "oid-1")
    _u(db_session, "amb@x.com", "oid-2")  # makes u ambiguous
    emp = _emp(db_session, "Staffer")
    db_session.add_all([
        UserClientAssignment(user_id=u.id, client_id=client.id, assignment_type=CLIENT_USER),
        EmployeeClientAssignment(employee_id=emp.id, client_id=client.id, source_key="k", status="CURRENT"),
    ])
    db_session.commit()

    reconcile_user(db_session, u, now=datetime.now(UTC))
    db_session.commit()
    assert u.derived_access_quarantined_at is not None

    scope = compute_scope(db_session, u, settings=READ_ON)
    assert client.id in scope.visible_client_ids  # direct CLIENT_USER grant unaffected
    assert emp.id in scope.visible_employee_ids


# --------------------------------------------------------------------------
# provisioning sets quarantine on the identity event (login path)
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


def _settings(**over):
    base = dict(
        environment="test", entra_tenant_id=TENANT_ID, entra_api_audience="api://x",
        entra_allowed_issuers=ISSUER, entra_required_scope="access_as_user",
        database_url="sqlite:///:memory:", derived_access_read_enabled=True,
        derived_access_login_reconcile_enabled=True,
    )
    base.update(over)
    return Settings(**base)


def _login(db, key, settings, **claims):
    now = int(time.time())
    base = {
        "iss": ISSUER, "aud": "api://x", "oid": "oid-q", "preferred_username": "p@x.com", "name": "P",
        "exp": now + 3600, "nbf": now - 60, "iat": now, "scp": "access_as_user",
    }
    base.update(claims)
    token = jwt.encode(base, key, algorithm="RS256", headers={"kid": KEY_ID})
    return get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db, settings=settings)


def test_verified_email_change_quarantines_derived_access_on_login(db_session, rsa_keypair):
    key, _ = rsa_keypair
    r1 = _emp(db_session, "R1", manager_email="p@x.com")
    _emp(db_session, "R2", manager_email="renamed@x.com")
    db_session.commit()

    # first login -> BP grant for R1, no quarantine
    user = _login(db_session, key, _settings(), preferred_username="p@x.com")
    assert user.derived_access_quarantined_at is None
    assert compute_scope(db_session, user, settings=_settings()).visible_employee_ids == {r1.id}

    # second login, same oid, DIFFERENT verified email
    user2 = _login(db_session, key, _settings(derived_access_login_reconcile_enabled=False),
                   preferred_username="renamed@x.com")
    # login reconcile is off this time, but provisioning still quarantined:
    assert user2.derived_access_quarantined_at is not None
    assert compute_scope(db_session, user2, settings=_settings()).visible_employee_ids == set()
    assert (
        db_session.query(AuditEvent).filter(AuditEvent.action == "identity.email_updated").count() == 1
    )

    # a later login WITH reconcile on validates the new identity and clears it
    user3 = _login(db_session, key, _settings(), preferred_username="renamed@x.com")
    assert user3.derived_access_quarantined_at is None
