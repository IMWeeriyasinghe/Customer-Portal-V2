"""
End-to-end tests for the get_current_user dependency itself (real signed
tokens + a real database session), not just decode_and_validate_token in
isolation. Covers the authentication scenarios explicitly required for
the live Entra SSO configuration: valid token, wrong tenant, wrong
audience, missing scope, expired token, an unknown (first-login) user
being provisioned rather than rejected, a revoked/deactivated user being
rejected, and the dev bypass being refused outside a dev deployment.
"""
import time

import pytest
from fastapi import HTTPException
from jose import jwk, jwt

from app.api.deps import get_current_user
from app.core.config import Settings
from app.models.user import User

TENANT_ID = "22222222-2222-2222-2222-222222222222"
OTHER_TENANT_ID = "33333333-3333-3333-3333-333333333333"
AUDIENCE = "api://49f510b9-87b1-4af6-bacf-2fef776affb6"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"
REQUIRED_SCOPE = "access_as_user"
KEY_ID = "test-key-1"


def _settings(**overrides) -> Settings:
    base = dict(
        environment="test",
        entra_tenant_id=TENANT_ID,
        entra_api_audience=AUDIENCE,
        entra_allowed_issuers=ISSUER,
        entra_required_scope=REQUIRED_SCOPE,
        database_url="sqlite:///:memory:",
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
        "iss": ISSUER,
        "aud": AUDIENCE,
        "oid": "11111111-aaaa-bbbb-cccc-111111111111",
        "preferred_username": "new.hire@dijitalteam.example",
        "name": "New Hire",
        "exp": now + 3600,
        "nbf": now - 60,
        "iat": now,
        "scp": REQUIRED_SCOPE,
    }
    base.update(overrides)
    return base


def test_valid_token_provisions_and_returns_a_new_user(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    token = _sign(private_key, _claims())

    user = get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings()
    )

    assert user.entra_object_id == "11111111-aaaa-bbbb-cccc-111111111111"
    assert user.email == "new.hire@dijitalteam.example"
    assert user.is_portal_admin is False  # never auto-admin (explicit requirement)


def test_v1_issuer_form_is_accepted_end_to_end_when_configured(db_session, rsa_keypair):
    """
    A real Microsoft-issued token for this tenant can carry the legacy v1
    issuer (sts.windows.net/<tenant>/) instead of the v2 issuer - the full
    get_current_user path (not just decode_and_validate_token) must accept
    it once ENTRA_ALLOWED_ISSUERS lists both forms for this tenant.
    """
    private_key, _ = rsa_keypair
    v1_issuer = f"https://sts.windows.net/{TENANT_ID}/"
    token = _sign(private_key, _claims(iss=v1_issuer))

    user = get_current_user(
        authorization=f"Bearer {token}",
        dev_user_email=None,
        db=db_session,
        settings=_settings(entra_allowed_issuers=f"{v1_issuer},{ISSUER}"),
    )

    assert user.entra_object_id == "11111111-aaaa-bbbb-cccc-111111111111"


def test_wrong_tenant_issuer_is_rejected(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    wrong_issuer = f"https://login.microsoftonline.com/{OTHER_TENANT_ID}/v2.0"
    token = _sign(private_key, _claims(iss=wrong_issuer))

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())
    assert exc_info.value.status_code == 401


def test_wrong_audience_is_rejected(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    token = _sign(private_key, _claims(aud="api://some-other-app"))

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())
    assert exc_info.value.status_code == 401


def test_missing_scope_is_rejected(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    claims = _claims()
    del claims["scp"]
    token = _sign(private_key, claims)

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())
    assert exc_info.value.status_code == 401


def test_expired_token_is_rejected(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    token = _sign(private_key, _claims(exp=int(time.time()) - 60))

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())
    assert exc_info.value.status_code == 401


def test_unknown_first_login_user_is_provisioned_with_no_relationship(db_session, rsa_keypair):
    """A never-seen Entra identity is authenticated (not rejected) with zero relationships - FLOW.md §13 case 2."""
    private_key, _ = rsa_keypair
    token = _sign(
        private_key, _claims(oid="brand-new-object-id", preferred_username="unknown@dijitalteam.example")
    )

    user = get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings()
    )

    assert user.entra_object_id == "brand-new-object-id"
    assert user.is_portal_admin is False


def test_revoked_inactive_user_is_rejected_even_with_a_valid_token(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    object_id = "deactivated-object-id"

    existing = User(
        entra_object_id=object_id,
        email="deactivated@dijitalteam.example",
        email_normalized="deactivated@dijitalteam.example",
        display_name="Deactivated User",
        is_active=False,
    )
    db_session.add(existing)
    db_session.commit()

    token = _sign(private_key, _claims(oid=object_id, preferred_username="deactivated@dijitalteam.example"))

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())
    assert exc_info.value.status_code == 401


@pytest.mark.parametrize("environment", ["test", "uat", "prod"])
def test_dev_bypass_header_is_ignored_outside_dev_even_with_no_bearer_token(db_session, environment):
    settings_kwargs = {"environment": environment}
    if environment in ("uat", "prod"):
        settings_kwargs.update(
            database_url="mssql+pyodbc://user:pass@server/db",
            entra_tenant_id=TENANT_ID,
            entra_api_audience=AUDIENCE,
            entra_allowed_issuers=ISSUER,
        )
    settings = _settings(**settings_kwargs)

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(
            authorization=None,
            dev_user_email="admin@dijitalteam.example",
            db=db_session,
            settings=settings,
        )
    assert exc_info.value.status_code == 401
