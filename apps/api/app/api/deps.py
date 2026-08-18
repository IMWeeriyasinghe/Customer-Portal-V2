from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.dev_auth import DEV_USER_HEADER, is_dev_auth_available, resolve_dev_user
from app.core.security import (
    TokenValidationError,
    decode_and_validate_token,
    extract_bearer_token,
)
from app.models.user import User
from app.services.provisioning import get_or_provision_user, resolve_entra_email
from app.services.scope import Scope, compute_scope


def get_current_user(
    authorization: str | None = Header(default=None),
    dev_user_email: str | None = Header(default=None, alias=DEV_USER_HEADER),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """
    Validates the Entra bearer token and returns the corresponding portal
    User, provisioning one on first login if needed. Any validation
    failure is a 401 — there is no unauthenticated fallback identity.

    Dev-only exception: if the server is deployed with ENVIRONMENT=dev
    (never a client-controllable value — see app/core/dev_auth.py) and the
    caller sends X-Dev-User-Email instead of a bearer token, the request
    is authenticated as that already-seeded user without validating a real
    Entra token. This never runs in uat/prod: is_dev_auth_available checks
    the server's own environment setting, not anything the client sends.
    """
    if is_dev_auth_available(settings) and dev_user_email and not authorization:
        user = resolve_dev_user(db, settings=settings, email=dev_user_email)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "error_code": "unknown_dev_user",
                    "message": f"No seeded dev user found for {dev_user_email!r}",
                },
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error_code": "account_deactivated", "message": "Account is deactivated"},
            )
        return user

    token = extract_bearer_token(authorization)

    try:
        claims = decode_and_validate_token(token, settings)
    except TokenValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": exc.code, "message": str(exc)},
        ) from exc

    object_id = claims.get("oid") or claims["sub"]
    email = resolve_entra_email(claims)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "missing_email_claim",
                "message": (
                    "Token has no usable email claim "
                    "(preferred_username/email/upn/unique_name all blank or absent)"
                ),
            },
        )
    display_name = (claims.get("name") or "").strip()

    user = get_or_provision_user(db, entra_object_id=object_id, email=email, display_name=display_name)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "account_deactivated", "message": "Account is deactivated"},
        )
    return user


def get_scope(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Scope:
    return compute_scope(db, current_user)


def require_portal_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_portal_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Portal Admin role required")
    return current_user
