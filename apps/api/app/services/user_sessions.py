"""
Application-session lifecycle (Phase 6).

ONE row per application session. Established on an authenticated request when
no active row already matches this user + (Entra ``sid`` claim when present,
else a coarse client fingerprint within a recency window). Multiple tabs
share one row. ``last_seen_at`` is throttled - no per-request write, no
heartbeat endpoint. Every function here is best-effort: it swallows its own
errors and rolls back its own sub-transaction so an authenticated request is
never broken by session bookkeeping.

Never stores a token / secret / raw IP / full user-agent.
"""
import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.user import User
from app.models.user_session import UserSession
from app.services.audit import record_audit_event

logger = logging.getLogger("app.auth")

# last_seen_at is refreshed at most this often.
SESSION_TOUCH_INTERVAL = timedelta(minutes=10)
# A session whose last_seen_at is older than this is closed (ended_reason
# "idle") by the lazy sweep on the user's next sign-in. Browser-close is not
# detectable; this is the honest approximation and roughly tracks an access
# token's usable lifetime.
SESSION_MAX_IDLE = timedelta(hours=12)
# When there is no trusted `sid` claim, an existing active row for the same
# user + fingerprint + auth instant within this window is reused rather than
# starting a new one. Shorter than SESSION_MAX_IDLE because the auth_time /
# auth_event discriminator now carries most of the "is this a new sign-in?"
# decision - the window is only the fallback when neither is available.
SESSION_FINGERPRINT_WINDOW = timedelta(hours=4)

_FINGERPRINT_SALT = "cpv2-session-fingerprint-v1"

# auth_event values (see UserSession.auth_event).
AUTH_EVENT_INTERACTIVE = "interactive"
AUTH_EVENT_PORTAL_SESSION = "portal_session"
AUTH_EVENT_REAUTH = "reauth"
AUTH_EVENT_RENEW = "renew"
AUTH_EVENT_DEV = "dev"


def compute_fingerprint(user_agent: str | None, client_ip: str | None) -> str:
    """One-way hash of (user-agent + first two IP octets). No raw PII stored."""
    ua = (user_agent or "").strip()[:400]
    ip = (client_ip or "").strip()
    ip_prefix = ".".join(ip.split(".")[:2]) if "." in ip else ip[:8]
    raw = f"{_FINGERPRINT_SALT}|{ua}|{ip_prefix}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:64]


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _epoch_to_dt(auth_time: int | float | None) -> datetime | None:
    if not auth_time:
        return None
    try:
        return datetime.fromtimestamp(float(auth_time), tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def establish_or_touch_session(
    db: Session,
    user: User,
    *,
    settings: Settings,
    auth_method: str,
    entra_sid: str | None,
    user_agent: str | None,
    client_ip: str | None,
    auth_time: int | float | None = None,
    auth_event_hint: str | None = None,
) -> UserSession | None:
    """
    Return the active UserSession for this request, creating it and writing one
    ``auth.session_started`` audit event on a genuinely new session (or a
    re-authentication), or None when session auditing is disabled or a
    bookkeeping error occurred.

    Trust model: a real Entra ``sid`` claim (``entra_sid``) and the ``auth_time``
    claim (``auth_time``) are authoritative. ``auth_event_hint`` is the SPA's
    ``X-Auth-Event`` header - a *hint only*, used to bias the decision when no
    trusted ``auth_time`` is available; it never overrides a claim. The
    ``auth_time`` value is the discriminator: a newer one for the same session
    key is a genuinely new sign-in even inside the reuse window.

    Terminology (``UserSession.auth_event`` on the row and ``details.event`` on
    the audit): ``interactive`` only when claim-backed; ``portal_session`` for a
    hint-only establishment; ``reauth`` when a newer ``auth_time`` supersedes a
    prior open row; ``renew`` for a silent renewal touch; ``dev`` for dev-auth.
    """
    if not getattr(settings, "session_audit_enabled", True):
        return None
    try:
        now = datetime.now(UTC)
        sid = (entra_sid or "").strip()[:64]
        fingerprint = compute_fingerprint(user_agent, client_ip)
        incoming_auth_at = _epoch_to_dt(auth_time)
        hint = (auth_event_hint or "").strip().lower()

        # Find the current open row for this session key.
        q = db.query(UserSession).filter(
            UserSession.user_id == user.id, UserSession.ended_at.is_(None)
        )
        if sid:
            existing = q.filter(UserSession.entra_session_id == sid).order_by(
                UserSession.started_at.desc()
            ).first()
        else:
            window_start = now - SESSION_FINGERPRINT_WINDOW
            existing = (
                q.filter(
                    UserSession.entra_session_id == "",
                    UserSession.client_fingerprint == fingerprint,
                    UserSession.started_at >= window_start,
                )
                .order_by(UserSession.started_at.desc())
                .first()
            )

        if existing is not None:
            existing_auth_at = _aware(existing.last_auth_at)
            # A trusted newer auth instant => a genuine re-authentication:
            # close the old row and open a new one with its own event.
            newer_auth = (
                incoming_auth_at is not None
                and existing_auth_at is not None
                and incoming_auth_at > existing_auth_at + timedelta(seconds=1)
            )
            if newer_auth:
                existing.ended_at = now
                existing.ended_reason = "superseded"
                db.flush()
                record_audit_event(
                    db,
                    actor_user_id=user.id,
                    action="auth.session_ended",
                    correlation_id=str(existing.id),
                    target_type="user_session",
                    target_id=str(existing.id),
                    details={"reason": "superseded"},
                    app_session_id=str(existing.id),
                    commit=False,
                )
                return _create_session_row(
                    db,
                    user=user,
                    settings=settings,
                    auth_method=auth_method,
                    sid=sid,
                    fingerprint=fingerprint,
                    now=now,
                    auth_at=incoming_auth_at,
                    event=AUTH_EVENT_REAUTH,
                )

            # Otherwise this is a refresh / silent renewal / another tab -
            # touch (throttled), count a renewal, never audit.
            touched = _aware(existing.last_seen_at) is None or (
                now - _aware(existing.last_seen_at) > SESSION_TOUCH_INTERVAL
            )
            if touched:
                existing.last_seen_at = now
            if hint == "renew":
                existing.renewal_count = (existing.renewal_count or 0) + 1
                existing.auth_event = AUTH_EVENT_RENEW
            if touched or hint == "renew":
                db.commit()
            return existing

        # No open row => a genuinely new session.
        if sid:
            for stale in q.filter(UserSession.entra_session_id == sid).all():
                stale.ended_at = now
                stale.ended_reason = "superseded"
            db.flush()

        if auth_method == "dev":
            event = AUTH_EVENT_DEV
        elif incoming_auth_at is not None:
            # Claim-backed: a trusted auth_time => a confirmed interactive sign-in.
            event = AUTH_EVENT_INTERACTIVE
        else:
            # No trusted auth_time. Even when the SPA's X-Auth-Event hint says
            # "interactive", record this as a portal-session establishment - a
            # hint is not authoritative Entra sign-in evidence.
            event = AUTH_EVENT_PORTAL_SESSION
        return _create_session_row(
            db,
            user=user,
            settings=settings,
            auth_method=auth_method,
            sid=sid,
            fingerprint=fingerprint,
            now=now,
            auth_at=incoming_auth_at,
            event=event,
        )
    except Exception as exc:  # noqa: BLE001 - session bookkeeping must never break auth
        db.rollback()
        logger.warning("session establish/touch failed for user=%s: %s", user.id, exc)
        return None


def _create_session_row(
    db: Session,
    *,
    user: User,
    settings: Settings,
    auth_method: str,
    sid: str,
    fingerprint: str,
    now: datetime,
    auth_at: datetime | None,
    event: str,
) -> UserSession:
    session_row = UserSession(
        user_id=user.id,
        started_at=now,
        last_seen_at=now,
        environment=settings.environment,
        auth_method=auth_method,
        entra_session_id=sid,
        client_fingerprint=fingerprint,
        auth_event=event,
        last_auth_at=auth_at,
    )
    db.add(session_row)
    db.flush()
    record_audit_event(
        db,
        actor_user_id=user.id,
        action="auth.session_started",
        correlation_id=str(session_row.id),
        target_type="user_session",
        target_id=str(session_row.id),
        details={"environment": settings.environment, "auth_method": auth_method, "event": event},
        app_session_id=str(session_row.id),
        commit=False,
    )
    db.commit()
    db.refresh(session_row)
    return session_row


def close_idle_sessions_for_user(db: Session, user_id: uuid.UUID) -> int:
    """
    Lazy sweep: close this user's active sessions whose last_seen_at is older
    than SESSION_MAX_IDLE, ended_reason 'idle'. Called opportunistically on a
    fresh establishment so no scheduler job is required. Best-effort.
    """
    try:
        cutoff = datetime.now(UTC) - SESSION_MAX_IDLE
        stale = (
            db.query(UserSession)
            .filter(
                UserSession.user_id == user_id,
                UserSession.ended_at.is_(None),
                UserSession.last_seen_at < cutoff,
            )
            .all()
        )
        for row in stale:
            row.ended_at = datetime.now(UTC)
            row.ended_reason = "idle"
        if stale:
            db.commit()
        return len(stale)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("idle-session sweep failed for user=%s: %s", user_id, exc)
        return 0


def close_all_idle_sessions(db: Session) -> int:
    """
    Global form of ``close_idle_sessions_for_user`` - close every user's active
    sessions whose ``last_seen_at`` is older than ``SESSION_MAX_IDLE``
    (``ended_reason`` 'idle'), writing one ``auth.session_ended`` (reason
    'idle') per row. Runs on the scheduler (a 30-minute tick) so no
    authenticated request pays for a lazy per-user sweep. Best-effort.
    """
    try:
        now = datetime.now(UTC)
        cutoff = now - SESSION_MAX_IDLE
        stale = (
            db.query(UserSession)
            .filter(UserSession.ended_at.is_(None), UserSession.last_seen_at < cutoff)
            .all()
        )
        for row in stale:
            row.ended_at = now
            row.ended_reason = "idle"
            record_audit_event(
                db,
                actor_user_id=row.user_id,
                action="auth.session_ended",
                correlation_id=str(row.id),
                target_type="user_session",
                target_id=str(row.id),
                details={"reason": "idle"},
                app_session_id=str(row.id),
                commit=False,
            )
        if stale:
            db.commit()
        return len(stale)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("global idle-session sweep failed: %s", exc)
        return 0


def end_session(db: Session, *, user_id: uuid.UUID, session_id: str | None, reason: str) -> bool:
    """
    Explicit close (logout). With a ``session_id`` closes exactly that active
    session; without one (the legacy SPA path) closes only the user's *newest*
    open session - never every row, so a sign-out in one browser does not
    silently end a still-live session on another device. Writes one
    ``auth.session_ended`` audit event per row closed. Best-effort.
    """
    try:
        now = datetime.now(UTC)
        q = db.query(UserSession).filter(
            UserSession.user_id == user_id, UserSession.ended_at.is_(None)
        )
        if session_id:
            try:
                q = q.filter(UserSession.id == uuid.UUID(str(session_id)))
            except (ValueError, TypeError):
                return False
            rows = q.all()
        else:
            newest = q.order_by(UserSession.started_at.desc()).first()
            rows = [newest] if newest is not None else []
        for row in rows:
            row.ended_at = now
            row.ended_reason = reason
            record_audit_event(
                db,
                actor_user_id=user_id,
                action="auth.session_ended",
                correlation_id=str(row.id),
                target_type="user_session",
                target_id=str(row.id),
                details={"reason": reason},
                app_session_id=str(row.id),
                commit=False,
            )
        db.commit()
        return bool(rows)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("session end failed for user=%s: %s", user_id, exc)
        return False
