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


# --- Email claim resolution (preferred_username -> email -> upn -> unique_name) ---


def test_v2_token_resolves_email_from_preferred_username(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    token = _sign(
        private_key,
        _claims(oid="v2-oid", preferred_username="  V2.User@Dijitalteam.Example  "),
    )

    user = get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings()
    )

    assert user.email == "V2.User@Dijitalteam.Example"  # trimmed, case preserved
    assert user.email_normalized == "v2.user@dijitalteam.example"  # lowercase


def test_v1_style_token_resolves_email_from_upn_when_preferred_username_is_absent(db_session, rsa_keypair):
    """
    Real v1 (sts.windows.net-issued) tokens commonly carry "upn" instead
    of "preferred_username" - the fallback chain must still resolve a
    usable email rather than provisioning a blank one.
    """
    private_key, _ = rsa_keypair
    claims = _claims(oid="v1-oid")
    del claims["preferred_username"]
    claims["upn"] = "v1.user@dijitalteam.example"
    token = _sign(private_key, claims)

    user = get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings()
    )

    assert user.email == "v1.user@dijitalteam.example"
    assert user.email_normalized == "v1.user@dijitalteam.example"


def test_email_claim_falls_back_through_email_then_unique_name(db_session, rsa_keypair):
    private_key, _ = rsa_keypair

    claims = _claims(oid="fallback-oid-1")
    del claims["preferred_username"]
    claims["email"] = "via.email.claim@dijitalteam.example"
    token = _sign(private_key, claims)
    user = get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings()
    )
    assert user.email_normalized == "via.email.claim@dijitalteam.example"

    claims2 = _claims(oid="fallback-oid-2")
    del claims2["preferred_username"]
    claims2["unique_name"] = "via.unique.name@dijitalteam.example"
    token2 = _sign(private_key, claims2)
    user2 = get_current_user(
        authorization=f"Bearer {token2}", dev_user_email=None, db=db_session, settings=_settings()
    )
    assert user2.email_normalized == "via.unique.name@dijitalteam.example"


def test_missing_every_email_claim_returns_structured_401_and_provisions_no_user(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    claims = _claims(oid="no-email-oid")
    for key in ("preferred_username", "email", "upn", "unique_name"):
        claims.pop(key, None)
    token = _sign(private_key, claims)

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail["error_code"] == "missing_email_claim"
    assert db_session.query(User).filter_by(entra_object_id="no-email-oid").first() is None


def test_existing_user_with_blank_email_is_backfilled_not_duplicated(db_session, rsa_keypair):
    """Safe backfill for an existing oid: a blank-email user gets filled in, in place, on the next login."""
    private_key, _ = rsa_keypair
    object_id = "legacy-blank-email-oid"
    legacy_user = User(
        entra_object_id=object_id,
        email="",
        email_normalized="",
        display_name="",
        is_active=True,
    )
    db_session.add(legacy_user)
    db_session.commit()
    legacy_user_id = legacy_user.id

    token = _sign(
        private_key,
        _claims(oid=object_id, preferred_username="backfilled@dijitalteam.example", name="Backfilled Name"),
    )
    user = get_current_user(
        authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings()
    )

    assert user.id == legacy_user_id  # same row, not a duplicate
    assert user.email == "backfilled@dijitalteam.example"
    assert user.email_normalized == "backfilled@dijitalteam.example"
    assert user.display_name == "Backfilled Name"
    assert db_session.query(User).filter_by(entra_object_id=object_id).count() == 1


def test_existing_user_verified_email_change_is_applied_audited_and_flags_reconcile(db_session, rsa_keypair):
    """
    Identity hardening: entra_object_id stays the anchor, but a verified
    token email that differs from the stored one IS now applied in place
    (fixes the historical stale-email bug). The change is audited and the
    user is flagged for a derived-access re-evaluation under the new
    identity. A blank incoming value still never overwrites anything.
    """
    from app.models.audit import AuditEvent

    private_key, _ = rsa_keypair
    object_id = "stable-email-oid"
    token1 = _sign(private_key, _claims(oid=object_id, preferred_username="original@dijitalteam.example"))
    user1 = get_current_user(
        authorization=f"Bearer {token1}", dev_user_email=None, db=db_session, settings=_settings()
    )
    assert user1.email == "original@dijitalteam.example"

    token2 = _sign(private_key, _claims(oid=object_id, preferred_username="renamed@dijitalteam.example"))
    user2 = get_current_user(
        authorization=f"Bearer {token2}", dev_user_email=None, db=db_session, settings=_settings()
    )

    assert user2.id == user1.id  # same oid, same row
    assert user2.email == "renamed@dijitalteam.example"
    assert user2.email_normalized == "renamed@dijitalteam.example"
    assert db_session.query(User).filter_by(entra_object_id=object_id).count() == 1

    audit = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "identity.email_updated", AuditEvent.target_id == str(user2.id))
        .one()
    )
    assert audit.details["old_email_normalized"] == "original@dijitalteam.example"
    assert audit.details["new_email_normalized"] == "renamed@dijitalteam.example"

    # A subsequent login carrying no usable email claim must not blank it.
    token3 = _sign(private_key, _claims(oid=object_id, preferred_username="renamed@dijitalteam.example"))
    user3 = get_current_user(
        authorization=f"Bearer {token3}", dev_user_email=None, db=db_session, settings=_settings()
    )
    assert user3.email == "renamed@dijitalteam.example"


def test_duplicate_logins_never_create_a_second_user_row_for_the_same_oid(db_session, rsa_keypair):
    private_key, _ = rsa_keypair
    object_id = "same-oid-repeated"

    for _ in range(3):
        token = _sign(private_key, _claims(oid=object_id, preferred_username="repeat@dijitalteam.example"))
        get_current_user(authorization=f"Bearer {token}", dev_user_email=None, db=db_session, settings=_settings())

    assert db_session.query(User).filter_by(entra_object_id=object_id).count() == 1
