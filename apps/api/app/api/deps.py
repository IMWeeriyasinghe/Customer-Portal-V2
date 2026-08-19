from datetime import UTC, datetime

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
from app.models.view_as import ViewAsSession
from app.services.audit import record_audit_event
from app.services.provisioning import get_or_provision_user, resolve_entra_email
from app.services.scope import Scope, compute_scope
from app.services.view_as_security import session_key_matches

VIEW_AS_SESSION_HEADER = "X-View-As-Session"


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


def _active_view_as_session(db: Session, *, actor_user_id, session_key: str) -> ViewAsSession | None:
    """
    Finds the actor's active (not ended, not expired) session whose
    key hash matches the presented raw key. A session that ONLY matches
    on actor_user_id (missing/wrong key) is deliberately not returned -
    this is the session-binding guarantee: a request from the same
    admin's other tab/device that never received the key resolves as the
    admin's own real scope, never the target's. An expired session is
    lazily closed here (audited as an automatic expiry) rather than left
    looking active.
    """
    candidates = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == actor_user_id, ViewAsSession.ended_at.is_(None))
        .all()
    )
    now = datetime.now(UTC)
    for session in candidates:
        expires_at = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=UTC)
        if expires_at <= now:
            session.ended_at = now
            session.ended_reason = "expired"
            db.commit()
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                action="view_as.expired",
                correlation_id=str(session.id),
                target_type="user",
                target_id=str(session.target_user_id),
            )
            continue
        if session_key_matches(session_key, session.session_key_hash):
            return session
    return None


def get_active_view_as_session(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    session_key: str | None = Header(default=None, alias=VIEW_AS_SESSION_HEADER),
) -> ViewAsSession | None:
    """Exposes the resolved session itself, not just the target user - callers like /me need the metadata."""
    if not session_key:
        return None
    return _active_view_as_session(db, actor_user_id=current_user.id, session_key=session_key)


def get_effective_user(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> User:
    """
    Returns the target user of an active, session-key-matched View-As
    session, or current_user unchanged when no valid session/key is
    presented. This is what makes View-As real (UAT Round 3 §6): every
    route that depends on Scope via get_scope() automatically becomes
    View-As-aware, with the authenticated identity (current_user) still
    available separately wherever audit attribution is needed.
    """
    if session is None:
        return current_user
    target = db.query(User).filter(User.id == session.target_user_id).first()
    return target or current_user


def get_scope(
    effective_user: User = Depends(get_effective_user),
    db: Session = Depends(get_db),
) -> Scope:
    return compute_scope(db, effective_user)


def require_portal_admin(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_portal_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Portal Admin role required")
    return current_user


def require_no_active_view_as(
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> None:
    """
    Refuses a mutating admin request while the caller is actively
    viewing-as someone else (UAT Round 3 §6: "prevent destructive Admin
    writes during View-As"). Add this dependency to every admin write
    route except the view-as start/end endpoints themselves.
    """
    if session is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is disabled while View-As is active. Exit View-As to make changes.",
        )
