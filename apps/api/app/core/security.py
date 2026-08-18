"""
Microsoft Entra ID JWT validation (FLOW.md §9, Gate 2).

Validates issuer, audience, signature (via the tenant's JWKS endpoint),
expiry, and the presence of a subject/object ID. This module never trusts
a caller-supplied identity claim without verifying it against these rules
first — Entra authenticates, FastAPI authorizes (FLOW.md §21).

JWKS keys are fetched over HTTPS and cached in-process with a TTL; a
network/JWKS failure surfaces as a 401 (fail closed), never as an
unauthenticated pass-through.
"""
import time
from typing import Any

import httpx
from fastapi import HTTPException, status
from jose import jwt
from jose.exceptions import JOSEError

from app.core.config import Settings

_JWKS_CACHE: dict[str, tuple[float, dict]] = {}
_JWKS_TTL_SECONDS = 3600


class TokenValidationError(Exception):
    pass


def _jwks_url(tenant_id: str) -> str:
    return f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"


def get_jwks(tenant_id: str) -> dict:
    now = time.time()
    cached = _JWKS_CACHE.get(tenant_id)
    if cached and cached[0] > now:
        return cached[1]

    try:
        response = httpx.get(_jwks_url(tenant_id), timeout=10)
        response.raise_for_status()
        jwks = response.json()
    except httpx.HTTPError as exc:
        raise TokenValidationError(f"Could not retrieve Entra signing keys: {exc}") from exc

    _JWKS_CACHE[tenant_id] = (now + _JWKS_TTL_SECONDS, jwks)
    return jwks


def decode_and_validate_token(token: str, settings: Settings) -> dict[str, Any]:
    """
    Returns validated claims on success. Raises TokenValidationError on any
    failure (bad signature, expired, wrong audience/issuer, missing
    subject). Callers must translate this to a 401 — never a default
    "authenticated" outcome.
    """
    if not settings.entra_tenant_id or not settings.entra_api_audience or not settings.entra_allowed_issuers_list:
        raise TokenValidationError("Entra validation is not configured")

    try:
        unverified_header = jwt.get_unverified_header(token)
    except JOSEError as exc:
        raise TokenValidationError(f"Malformed token header: {exc}") from exc

    kid = unverified_header.get("kid")
    if not kid:
        raise TokenValidationError("Token header missing 'kid'")

    jwks = get_jwks(settings.entra_tenant_id)
    signing_key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
    if not signing_key:
        raise TokenValidationError("No matching signing key found for token 'kid'")

    try:
        # jose.jwt.decode verifies the signature, "exp", and "nbf" (both on
        # by default) in addition to "aud" here — issuer is checked
        # explicitly below against an allow-list instead of jose's built-in
        # check, so a single-tenant issuer string match is unambiguous.
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=settings.entra_api_audience,
            options={"verify_iss": False},
        )
    except JOSEError as exc:
        raise TokenValidationError(f"Token signature/claims validation failed: {exc}") from exc

    issuer = claims.get("iss", "")
    if issuer not in settings.entra_allowed_issuers_list:
        raise TokenValidationError(f"Issuer '{issuer}' is not in the allowed issuer list")

    object_id = claims.get("oid") or claims.get("sub")
    if not object_id:
        raise TokenValidationError("Token missing 'oid'/'sub' (object id)")

    if settings.entra_required_scope:
        # Delegated (user) tokens carry space-separated scopes in "scp".
        granted_scopes = (claims.get("scp") or "").split()
        if settings.entra_required_scope not in granted_scopes:
            raise TokenValidationError(
                f"Token is missing the required delegated scope {settings.entra_required_scope!r}"
            )

    return claims


def extract_bearer_token(authorization_header: str | None) -> str:
    if not authorization_header or not authorization_header.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    return authorization_header.split(" ", 1)[1].strip()
