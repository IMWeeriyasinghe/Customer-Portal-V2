import logging
import time as _time
from datetime import UTC, datetime

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.dev_auth import DEV_USER_HEADER, is_dev_auth_available, resolve_dev_user
from app.core.security import (
    TokenValidationError,
    decode_and_validate_token,
    extract_bearer_token,
)
from app.models.audit import AuditEvent
from app.models.preassignment import STATUS_APPROVED, STATUS_PENDING, PortalPreassignment
from app.models.rbac import BASELINE_PERMISSIONS, ROLES_IMPLYING_UNRESTRICTED
from app.models.user import User
from app.models.view_as import TARGET_KIND_PROSPECTIVE, ViewAsSession
from app.repositories.rbac import active_role_keys_for_user
from app.services.audit import record_audit_event
from app.services.derived_access import (
    DERIVED_ACCESS_STALE_AFTER,
    PROSPECTIVE_SCOPE_USER_ID,
    compute_prospective_scope,
    reconcile_user,
)
from app.services.derived_access_config import resolve_effective_config
from app.services.permissions import EMPTY_PERMISSION_SET, PermissionSet, compute_permissions
from app.services.provisioning import get_or_provision_user, resolve_entra_email
from app.services.scope import Scope, compute_scope
from app.services.user_sessions import compute_fingerprint, establish_or_touch_session
from app.services.view_as_lifecycle import close_expired_view_as_sessions
from app.services.view_as_security import session_key_matches

logger = logging.getLogger("app.auth")

VIEW_AS_SESSION_HEADER = "X-View-As-Session"

# Process-local throttle for the per-request application-session
# establish/touch. Within SESSION_TOUCH_INTERVAL the same (user, session key)
# has nothing to do - the touch is itself 10-min throttled and no new session
# row can appear for an unchanged key - so the 2-3 SELECTs establish_or_touch
# would run on every authenticated request (times ~10 for the Management
# fan-out) are skipped. Keyed on (user_id, sid-or-fingerprint); a genuinely
# new sign-in has a different key and is never throttled. The global idle
# sweep moved to the scheduler (see app/services/scheduler.py).
_SESSION_TRACK_SEEN: dict[tuple, float] = {}
_SESSION_TRACK_SEEN_MAX = 20_000


def _should_reconcile_derived_access(db: Session, user: User) -> bool:
    """
    Narrow derived-access reconciliation runs on an authenticated request
    only when one of these holds - never on every ordinary API call:
      - the user has never been reconciled (freshly provisioned);
      - an admin/full-sync flagged the user for re-evaluation;
      - a matching unconverted pre-assignment exists;
      - the last reconcile is older than DERIVED_ACCESS_STALE_AFTER.
    """
    if user.derived_access_reconciled_at is None or user.needs_derived_reconcile:
        return True
    last = user.derived_access_reconciled_at
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    if datetime.now(UTC) - last >= DERIVED_ACCESS_STALE_AFTER:
        return True
    if user.email_normalized:
        pending = (
            db.query(PortalPreassignment.id)
            .filter(
                PortalPreassignment.email_normalized == user.email_normalized,
                PortalPreassignment.status.in_((STATUS_PENDING, STATUS_APPROVED)),
            )
            .first()
        )
        if pending is not None:
            return True
    return False


def _maybe_reconcile_derived_access(db: Session, user: User, settings: Settings) -> None:
    """
    Best-effort narrow reconcile on an authenticated request.

    - Gated by the effective derived-access config's login_reconcile flag
      (database-backed operational config if a row exists - phase==ACTIVE
      AND auto_maintenance_enabled - else the deployment-default
      DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED setting; see
      app/services/derived_access_config.py). When off, this does nothing
      at all - no derived grant is created/verified/revoked on a login. An
      identity quarantine set earlier (by provisioning, when the verified
      email changed or a duplicate was seen) still stands, so
      compute_scope() keeps ignoring that user's derived grants regardless.
    - A reconcile failure never turns a valid login into a 500. A
      transient exception on an otherwise-stable identity is rolled back
      (prior grants retained for a grace period, audited, retried next
      time). reconcile_user() itself is what sets/clears the identity
      quarantine for an identity-sensitive failure - and that write is
      part of the same transaction, so a rollback here also rolls back a
      quarantine that a transient error triggered mid-pass, which is
      correct: the persisted quarantine only survives when it was set at
      the actual identity event.
    """
    if not resolve_effective_config(db, settings).login_reconcile_enabled:
        return
    if not _should_reconcile_derived_access(db, user):
        return
    try:
        reconcile_user(db, user)
        user.derived_access_reconciled_at = datetime.now(UTC)
        user.needs_derived_reconcile = False
        db.commit()
    except Exception as exc:  # noqa: BLE001 - login must not fail on reconcile trouble
        db.rollback()
        logger.warning("derived-access reconcile failed for user=%s: %s", user.id, exc)
        try:
            db.add(
                AuditEvent(
                    actor_user_id=user.id,
                    action="derived_access.reconciliation_failed",
                    correlation_id=str(user.id),
                    target_type="user",
                    target_id=str(user.id),
                    details={"reason": "exception", "detail": str(exc)[:500]},
                )
            )
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()


def _request_ua_ip(request: "Request | None") -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    ua = request.headers.get("user-agent")
    ip = request.headers.get("x-forwarded-for") or (request.client.host if request.client else None)
    if ip and "," in ip:
        ip = ip.split(",", 1)[0].strip()
    return ua, ip


def _audit_login_failed(db: Session, *, user: User, reason: str) -> None:
    """Best-effort: a token/header WAS presented and resolved to a known identity, but is refused."""
    try:
        record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.login_failed",
            correlation_id=str(user.id),
            target_type="user",
            target_id=str(user.id),
            details={"reason": reason},
        )
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("auth.login_failed audit write failed for user=%s: %s", user.id, exc)


def _auth_hints(request: "Request | None") -> tuple[str | None, int | None]:
    """
    The SPA's session hints: X-Auth-Event ("interactive" | "renew") and
    X-Auth-Time (epoch seconds). Hints only - never authoritative Entra sign-in
    evidence; a trusted `auth_time` claim always wins. A missing/garbage header
    is simply ignored.
    """
    if request is None:
        return None, None
    event = request.headers.get("x-auth-event")
    raw_time = request.headers.get("x-auth-time")
    auth_time: int | None = None
    if raw_time:
        try:
            auth_time = int(float(raw_time))
        except (TypeError, ValueError):
            auth_time = None
    return event, auth_time


def _track_session(
    db: Session,
    user: User,
    *,
    settings: Settings,
    auth_method: str,
    sid: str | None,
    request: "Request | None",
    claim_auth_time: int | float | None = None,
) -> None:
    """
    Best-effort application-session establishment/touch. Never breaks auth.
    Stashes the resolved app-session id on ``request.state.app_session_id`` for
    ``/me`` and audit correlation.

    Throttled process-locally: within ``settings.session_track_request_throttle_seconds``
    a repeat call for the same (user, session key, auth instant) is a no-op, so
    the ~10-request Management fan-out no longer each pays the establish/touch
    SELECTs. An interactive/re-auth signal (a new ``auth_time``, or the SPA's
    ``X-Auth-Event: interactive`` hint) bypasses the throttle so a genuine new
    sign-in is always recorded. The global idle sweep runs on the scheduler.
    """
    if not getattr(settings, "session_audit_enabled", True):
        return
    ua, ip = _request_ua_ip(request)
    hint_event, hint_auth_time = _auth_hints(request)
    auth_time = claim_auth_time if claim_auth_time is not None else hint_auth_time
    throttle = getattr(settings, "session_track_request_throttle_seconds", 600)
    key = (
        user.id,
        (sid or "").strip() or compute_fingerprint(ua, ip),
        int(auth_time) if auth_time else 0,
    )
    now = _time.monotonic()
    bypass_throttle = (hint_event or "").strip().lower() == "interactive"
    if throttle and not bypass_throttle:
        last = _SESSION_TRACK_SEEN.get(key)
        if last is not None and (now - last) < throttle:
            return
    try:
        session_row = establish_or_touch_session(
            db,
            user,
            settings=settings,
            auth_method=auth_method,
            entra_sid=sid,
            user_agent=ua,
            client_ip=ip,
            auth_time=auth_time,
            auth_event_hint=hint_event,
        )
        if session_row is not None:
            if request is not None:
                request.state.app_session_id = str(session_row.id)
            if throttle:
                _SESSION_TRACK_SEEN[key] = now
                if len(_SESSION_TRACK_SEEN) > _SESSION_TRACK_SEEN_MAX:
                    cutoff = now - throttle
                    for k in [k for k, ts in _SESSION_TRACK_SEEN.items() if ts < cutoff]:
                        _SESSION_TRACK_SEEN.pop(k, None)
    except Exception as exc:  # noqa: BLE001 - session bookkeeping must never break auth
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            pass
        logger.warning("session tracking failed for user=%s: %s", user.id, exc)


def get_current_user(
    request: Request = None,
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

    Side effect (Phase 6, best-effort, flag-gated by SESSION_AUDIT_ENABLED):
    on a successful auth this establishes/touches the caller's application
    session (user_sessions) and writes auth.session_started once per session;
    on a presented-but-refused identity (deactivated account) it writes
    auth.login_failed. Neither can break the request.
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
            _audit_login_failed(db, user=user, reason="account_deactivated")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error_code": "account_deactivated", "message": "Account is deactivated"},
            )
        _maybe_reconcile_derived_access(db, user, settings)
        _track_session(db, user, settings=settings, auth_method="dev", sid=None, request=request)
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
        _audit_login_failed(db, user=user, reason="account_deactivated")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error_code": "account_deactivated", "message": "Account is deactivated"},
        )
    _maybe_reconcile_derived_access(db, user, settings)
    _track_session(
        db,
        user,
        settings=settings,
        auth_method="entra",
        sid=claims.get("sid"),
        request=request,
        # `auth_time` is a standard OIDC claim (epoch seconds of the last
        # interactive authentication). Present only when the app registration
        # emits it as an access-token optional claim - trusted when it is.
        claim_auth_time=claims.get("auth_time"),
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
    close_expired_view_as_sessions(db, actor_user_id=actor_user_id)
    candidates = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == actor_user_id, ViewAsSession.ended_at.is_(None))
        .all()
    )
    for session in candidates:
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

    A PROSPECTIVE session (Task 5) has no `users` row to resolve - there is
    deliberately no branch for it here: session.target_user_id is NULL, so
    the query below matches nothing and this correctly falls back to
    current_user (the real admin) for identity/audit plumbing, exactly as
    the "no valid session" case does. get_scope() below is what actually
    substitutes the prospective scope for such a session - never this
    function, which never returns a fabricated/placeholder User row.
    """
    if session is None:
        return current_user
    target = db.query(User).filter(User.id == session.target_user_id).first()
    return target or current_user


def get_scope(
    effective_user: User = Depends(get_effective_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
) -> Scope:
    """
    Ordinarily just compute_scope(effective_user). A PROSPECTIVE View-As
    session (Task 5 - previewing a legitimate BP/CM/pre-assigned identity
    before their first login) instead computes the scope straight from the
    source relationship via compute_prospective_scope(), since there is no
    `users` row/derived_access_grants for get_effective_user to resolve.

    Fail-closed: if the previewed identity's source relationship has
    disappeared since the session started (e.g. an admin removed the
    pre-assignment mid-preview), this returns an empty, non-admin scope -
    never silently falls back to the admin's own broad scope.
    """
    if session is not None and session.target_kind == TARGET_KIND_PROSPECTIVE:
        result = compute_prospective_scope(db, session.prospective_email_normalized or "")
        if result.eligible and result.scope is not None:
            return result.scope
        return Scope(user_id=PROSPECTIVE_SCOPE_USER_ID, is_portal_admin=False)
    return compute_scope(db, effective_user)


def get_permissions(
    effective_user: User = Depends(get_effective_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
) -> PermissionSet:
    """
    View-As-aware permission resolver, mirroring get_scope(): resolved for
    the effective identity, not the real signed-in admin, so viewing-as a
    delegated role shows exactly that role's capabilities. A PROSPECTIVE
    session (Task 5 preview - no `users` row exists for it) has no
    permissions of its own; only the previewed identity's DATA (via
    get_scope) is shown, never any capability, since a preview target has
    never actually been granted anything through this system.
    """
    if session is not None and session.target_kind == TARGET_KIND_PROSPECTIVE:
        return EMPTY_PERMISSION_SET
    return compute_permissions(db, effective_user)


def get_client_service_permissions(
    permissions: PermissionSet = Depends(get_permissions),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> PermissionSet:
    """
    Permissions used ONLY for Client Services *visibility/read* checks
    (v2.17.2). Identical to get_permissions, except that a PROSPECTIVE
    View-As preview is given the BASELINE keys - exactly what that person
    will hold on first sign-in - instead of nothing, so previewing a
    BambooHR-derived Client Manager shows the Client Services they will
    actually get. Baseline keys never authorize on their own: eligibility
    still requires an active relationship to an active external client (from
    the preview's own data scope), and every write path stays refused during
    View-As by require_no_active_view_as. Never use this for anything else.
    """
    if session is not None and session.target_kind == TARGET_KIND_PROSPECTIVE:
        return PermissionSet(permissions=frozenset(BASELINE_PERMISSIONS))
    return permissions


def require_portal_admin(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    # v2.29.0: the legacy column OR an active Portal Administrator / Portal
    # Super Administrator role - a role-only (Super) Administrator is never
    # treated as less than an administrator.
    if not current_user.is_portal_admin and not (
        active_role_keys_for_user(db, current_user.id) & set(ROLES_IMPLYING_UNRESTRICTED)
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Portal Admin role required")
    return current_user


def require_permission(key: str):
    """
    Dependency factory - the RBAC-granular successor to require_portal_admin,
    same contract (returns the actor User, 403 on miss) so a route just swaps
    which dependency it uses.

    Deliberately checks the REAL signed-in actor (get_current_user), never
    the View-As effective identity - this preserves require_portal_admin's
    existing behaviour exactly: an admin's own management routes stay gated
    on the admin's own permissions regardless of any active View-As session
    (the separate require_no_active_view_as dependency is what actually
    blocks mutating admin routes during View-As; read-only admin routes have
    never depended on who is being previewed, and must not start to).
    get_permissions (View-As-aware) is the one to use instead when a route's
    concern is "what can the EFFECTIVE identity do" rather than "is the
    signed-in admin allowed to administer" - none of the routes converted to
    require_permission in this codebase are that kind.
    """

    def _dependency(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if not compute_permissions(db, current_user).has(key):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Missing permission: {key}")
        return current_user

    return _dependency


def require_any_permission(*keys: str):
    """Same contract as require_permission, but passes if the actor holds ANY of the given keys."""

    def _dependency(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if not compute_permissions(db, current_user).has_any(keys):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"Missing permission (any of): {', '.join(keys)}"
            )
        return current_user

    return _dependency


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
