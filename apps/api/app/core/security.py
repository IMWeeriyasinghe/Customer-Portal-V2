"""
Microsoft Entra ID JWT validation (FLOW.md §9, Gate 2).

Validates issuer, audience, signature (via the tenant's JWKS endpoint),
expiry, and the presence of a subject/object ID. This module never trusts
a caller-supplied identity claim without verifying it against these rules
first — Entra authenticates, FastAPI authorizes (FLOW.md §21).

JWKS keys are fetched over HTTPS and cached in-process with a TTL; a
network/JWKS failure surfaces as a 401 (fail closed), never as an
unauthenticated pass-through.

Every failure is logged at WARNING with a sanitized category plus the
token's own iss/aud claims (not secrets — they identify the tenant/API,
not the caller) and whether oid/scopes were present. The raw token is
never logged.
"""
import logging
import time
from typing import Any

import httpx
from fastapi import HTTPException, status
from jose import jwt
from jose.exceptions import ExpiredSignatureError, JOSEError

from app.core.config import Settings

logger = logging.getLogger("app.auth")

_JWKS_CACHE: dict[str, tuple[float, dict]] = {}
_JWKS_TTL_SECONDS = 3600


class TokenValidationError(Exception):
    """
    code is a short, stable category a caller (get_current_user) can map
    to a structured error response — never derived from free-text
    exception messages, which may change wording without notice.
    """

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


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
        raise TokenValidationError(
            f"Could not retrieve Entra signing keys: {exc}", code="jwks_unavailable"
        ) from exc

    _JWKS_CACHE[tenant_id] = (now + _JWKS_TTL_SECONDS, jwks)
    return jwks


def _log_failure(code: str, *, claims: dict[str, Any] | None = None) -> None:
    claims = claims or {}
    scopes = (claims.get("scp") or "").split()
    logger.warning(
        "Entra token validation failed: category=%s iss=%s aud=%s oid_present=%s scopes=%s",
        code,
        claims.get("iss", "<unknown>"),
        claims.get("aud", "<unknown>"),
        bool(claims.get("oid") or claims.get("sub")),
        scopes or "<none>",
    )


def decode_and_validate_token(token: str, settings: Settings) -> dict[str, Any]:
    """
    Returns validated claims on success. Raises TokenValidationError (with
    a stable .code) on any failure (bad signature, expired, wrong
    audience/issuer, missing subject/scope). Callers must translate this
    to a 401 — never a default "authenticated" outcome.
    """
    accepted_audiences = settings.entra_accepted_audiences_list
    if not settings.entra_tenant_id or not accepted_audiences or not settings.entra_allowed_issuers_list:
        _log_failure("not_configured")
        raise TokenValidationError("Entra validation is not configured", code="not_configured")

    try:
        unverified_header = jwt.get_unverified_header(token)
    except JOSEError as exc:
        _log_failure("malformed_token")
        raise TokenValidationError(f"Malformed token header: {exc}", code="malformed_token") from exc

    kid = unverified_header.get("kid")
    if not kid:
        _log_failure("malformed_token")
        raise TokenValidationError("Token header missing 'kid'", code="malformed_token")

    try:
        jwks = get_jwks(settings.entra_tenant_id)
    except TokenValidationError:
        raise
    signing_key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
    if not signing_key:
        _log_failure("no_matching_key")
        raise TokenValidationError("No matching signing key found for token 'kid'", code="no_matching_key")

    try:
        # jose.jwt.decode verifies the signature, "exp", and "nbf" (both on
        # by default). Audience is verified explicitly below against a
        # configured accepted-audience LIST (jose's own audience= param
        # only supports a single string, and a real Microsoft v2 access
        # token's "aud" is commonly the bare API client-id GUID rather than
        # the api://<guid> Application ID URI a caller requests as its
        # scope prefix — both are legitimate for the same API). Issuer is
        # likewise checked explicitly below against an allow-list instead
        # of jose's built-in single-string check, since a real token for
        # one tenant can legitimately carry either the v1 issuer
        # (sts.windows.net/<tenant>/) or the v2 issuer
        # (login.microsoftonline.com/<tenant>/v2.0) — the list is still an
        # explicit, tenant-scoped allow-list, never a wildcard.
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            options={"verify_aud": False, "verify_iss": False},
        )
    except ExpiredSignatureError as exc:
        _log_failure("expired_token")
        raise TokenValidationError(f"Token has expired: {exc}", code="expired_token") from exc
    except JOSEError as exc:
        _log_failure("signature_or_claims_invalid")
        raise TokenValidationError(
            f"Token signature/claims validation failed: {exc}", code="invalid_token"
        ) from exc

    audience = claims.get("aud", "")
    if audience not in accepted_audiences:
        _log_failure("invalid_audience", claims=claims)
        raise TokenValidationError(
            f"Audience {audience!r} is not in the accepted audience list", code="invalid_audience"
        )

    issuer = claims.get("iss", "")
    if issuer not in settings.entra_allowed_issuers_list:
        _log_failure("invalid_issuer", claims=claims)
        raise TokenValidationError(f"Issuer '{issuer}' is not in the allowed issuer list", code="invalid_issuer")

    object_id = claims.get("oid") or claims.get("sub")
    if not object_id:
        _log_failure("missing_object_id", claims=claims)
        raise TokenValidationError("Token missing 'oid'/'sub' (object id)", code="missing_object_id")

    if settings.entra_required_scope:
        # Delegated (user) tokens carry space-separated scopes in "scp".
        granted_scopes = (claims.get("scp") or "").split()
        if settings.entra_required_scope not in granted_scopes:
            _log_failure("missing_scope", claims=claims)
            raise TokenValidationError(
                f"Token is missing the required delegated scope {settings.entra_required_scope!r}",
                code="missing_scope",
            )

    return claims


def extract_bearer_token(authorization_header: str | None) -> str:
    if not authorization_header or not authorization_header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "missing_bearer_token", "message": "Missing bearer token"},
        )
    return authorization_header.split(" ", 1)[1].strip()
