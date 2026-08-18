"""
Unit tests for Entra JWT validation (app/core/security.py), independent of
the authorization matrix tests (which stub get_current_user entirely).
Uses a locally generated RSA key pair and a monkeypatched JWKS fetch so no
network access or real Entra tenant is required.
"""
import time

import pytest
from jose import jwk, jwt

from app.core import security
from app.core.config import Settings

TENANT_ID = "11111111-1111-1111-1111-111111111111"
AUDIENCE = "api://diji-customer-portal"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"
KEY_ID = "test-key-1"


def _settings() -> Settings:
    return Settings(
        environment="test",
        entra_tenant_id=TENANT_ID,
        entra_api_audience=AUDIENCE,
        entra_allowed_issuers=ISSUER,
        database_url="sqlite:///:memory:",
    )


@pytest.fixture()
def rsa_keypair():
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = jwk.construct(private_key.public_key(), algorithm="RS256").to_dict()
    public_jwk["kid"] = KEY_ID
    public_jwk["use"] = "sig"
    return private_key, {"keys": [public_jwk]}


def _sign(private_key, claims: dict) -> str:
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": KEY_ID})


def _base_claims() -> dict:
    now = int(time.time())
    return {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "oid": "user-object-id",
        "exp": now + 3600,
        "nbf": now - 60,
        "iat": now,
        "scp": "access_as_user",
    }


def test_valid_token_is_accepted(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    token = _sign(private_key, _base_claims())
    claims = security.decode_and_validate_token(token, _settings())
    assert claims["oid"] == "user-object-id"


def test_wrong_audience_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    claims["aud"] = "api://someone-else"
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_wrong_issuer_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    claims["iss"] = "https://login.microsoftonline.com/some-other-tenant/v2.0"
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_expired_token_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    claims["exp"] = int(time.time()) - 60
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_missing_object_id_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    del claims["oid"]
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_missing_scope_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    del claims["scp"]
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_wrong_scope_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    claims["scp"] = "some_other_scope"
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_not_before_in_the_future_is_rejected(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    claims["nbf"] = int(time.time()) + 3600
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_bare_guid_audience_is_accepted_when_configured(monkeypatch, rsa_keypair):
    """
    Real Microsoft v2 access tokens for an API registered with an
    Application ID URI commonly carry the bare client-id GUID as "aud"
    rather than the "api://<guid>" URI the SPA requests as its scope
    prefix. ENTRA_ACCEPTED_AUDIENCES must accept this real token shape
    without weakening validation to "any audience".
    """
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    bare_guid = "49f510b9-87b1-4af6-bacf-2fef776affb6"
    settings = Settings(
        environment="test",
        entra_tenant_id=TENANT_ID,
        entra_api_audience=f"api://{bare_guid}",
        entra_accepted_audiences=bare_guid,
        entra_allowed_issuers=ISSUER,
        database_url="sqlite:///:memory:",
    )

    claims = _base_claims()
    claims["aud"] = bare_guid
    token = _sign(private_key, claims)

    validated = security.decode_and_validate_token(token, settings)
    assert validated["aud"] == bare_guid


def test_audience_outside_accepted_list_is_still_rejected(monkeypatch, rsa_keypair):
    """Accepting a second, real token shape must never widen validation to arbitrary audiences."""
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    settings = Settings(
        environment="test",
        entra_tenant_id=TENANT_ID,
        entra_api_audience=AUDIENCE,
        entra_accepted_audiences="49f510b9-87b1-4af6-bacf-2fef776affb6",
        entra_allowed_issuers=ISSUER,
        database_url="sqlite:///:memory:",
    )

    claims = _base_claims()
    claims["aud"] = "some-completely-unrelated-app"
    token = _sign(private_key, claims)

    with pytest.raises(security.TokenValidationError) as exc_info:
        security.decode_and_validate_token(token, settings)
    assert exc_info.value.code == "invalid_audience"


def test_error_codes_are_stable_categories(monkeypatch, rsa_keypair):
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    claims = _base_claims()
    claims["aud"] = "wrong"
    token = _sign(private_key, claims)
    with pytest.raises(security.TokenValidationError) as exc_info:
        security.decode_and_validate_token(token, _settings())
    assert exc_info.value.code == "invalid_audience"

    claims = _base_claims()
    claims["iss"] = "https://login.microsoftonline.com/other-tenant/v2.0"
    token = _sign(private_key, claims)
    with pytest.raises(security.TokenValidationError) as exc_info:
        security.decode_and_validate_token(token, _settings())
    assert exc_info.value.code == "invalid_issuer"

    claims = _base_claims()
    claims["exp"] = int(time.time()) - 60
    token = _sign(private_key, claims)
    with pytest.raises(security.TokenValidationError) as exc_info:
        security.decode_and_validate_token(token, _settings())
    assert exc_info.value.code == "expired_token"

    claims = _base_claims()
    del claims["scp"]
    token = _sign(private_key, claims)
    with pytest.raises(security.TokenValidationError) as exc_info:
        security.decode_and_validate_token(token, _settings())
    assert exc_info.value.code == "missing_scope"


def test_both_v1_and_v2_issuers_are_accepted_for_the_same_tenant(monkeypatch, rsa_keypair):
    """
    A real Microsoft-issued token for one tenant can legitimately carry
    either the legacy v1 issuer (sts.windows.net/<tenant>/) or the v2
    issuer (login.microsoftonline.com/<tenant>/v2.0) depending on the
    token version Entra minted - ENTRA_ALLOWED_ISSUERS must accept both
    for the real Dev tenant without accepting any other tenant.
    """
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    real_tenant_id = "2abce006-6ea2-4675-b39d-33e0a54c46c7"
    v1_issuer = f"https://sts.windows.net/{real_tenant_id}/"
    v2_issuer = f"https://login.microsoftonline.com/{real_tenant_id}/v2.0"
    settings = Settings(
        environment="test",
        entra_tenant_id=real_tenant_id,
        entra_api_audience=AUDIENCE,
        entra_allowed_issuers=f"{v1_issuer},{v2_issuer}",
        database_url="sqlite:///:memory:",
    )

    for issuer in (v1_issuer, v2_issuer):
        claims = _base_claims()
        claims["iss"] = issuer
        token = _sign(private_key, claims)

        validated = security.decode_and_validate_token(token, settings)
        assert validated["iss"] == issuer


def test_a_different_tenants_issuer_is_still_rejected(monkeypatch, rsa_keypair):
    """Accepting the v1 issuer form must never widen validation to another tenant's issuer."""
    private_key, jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: jwks)

    real_tenant_id = "2abce006-6ea2-4675-b39d-33e0a54c46c7"
    other_tenant_id = "99999999-9999-9999-9999-999999999999"
    settings = Settings(
        environment="test",
        entra_tenant_id=real_tenant_id,
        entra_api_audience=AUDIENCE,
        entra_allowed_issuers=(
            f"https://sts.windows.net/{real_tenant_id}/,"
            f"https://login.microsoftonline.com/{real_tenant_id}/v2.0"
        ),
        database_url="sqlite:///:memory:",
    )

    for issuer in (
        f"https://sts.windows.net/{other_tenant_id}/",
        f"https://login.microsoftonline.com/{other_tenant_id}/v2.0",
    ):
        claims = _base_claims()
        claims["iss"] = issuer
        token = _sign(private_key, claims)

        with pytest.raises(security.TokenValidationError) as exc_info:
            security.decode_and_validate_token(token, settings)
        assert exc_info.value.code == "invalid_issuer"


def test_unmatched_kid_is_rejected(monkeypatch, rsa_keypair):
    private_key, _jwks = rsa_keypair
    monkeypatch.setattr(security, "get_jwks", lambda tenant_id: {"keys": []})

    token = _sign(private_key, _base_claims())

    with pytest.raises(security.TokenValidationError):
        security.decode_and_validate_token(token, _settings())


def test_extract_bearer_token_requires_header():
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        security.extract_bearer_token(None)

    with pytest.raises(HTTPException):
        security.extract_bearer_token("NotBearer xyz")

    assert security.extract_bearer_token("Bearer abc.def.ghi") == "abc.def.ghi"
