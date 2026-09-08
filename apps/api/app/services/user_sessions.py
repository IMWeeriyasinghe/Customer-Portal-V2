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
# When there is no `sid` claim, an existing active row for the same user +
# fingerprint within this window is reused rather than starting a new one.
SESSION_FINGERPRINT_WINDOW = timedelta(hours=12)

_FINGERPRINT_SALT = "cpv2-session-fingerprint-v1"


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


def establish_or_touch_session(
    db: Session,
    user: User,
    *,
    settings: Settings,
    auth_method: str,
    entra_sid: str | None,
    user_agent: str | None,
    client_ip: str | None,
) -> UserSession | None:
    """
    Returns the active UserSession for this request (creating it and writing a
    single ``auth.session_started`` audit event on first establishment), or
    None when session auditing is disabled or a bookkeeping error occurred.
    """
    if not getattr(settings, "session_audit_enabled", True):
        return None
    try:
        now = datetime.now(UTC)
        sid = (entra_sid or "").strip()[:64]
        fingerprint = compute_fingerprint(user_agent, client_ip)

        # Match an existing active session.
        q = db.query(UserSession).filter(
            UserSession.user_id == user.id, UserSession.ended_at.is_(None)
        )
        if sid:
            existing = q.filter(UserSession.entra_session_id == sid).first()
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
            if _aware(existing.last_seen_at) is None or (
                now - _aware(existing.last_seen_at) > SESSION_TOUCH_INTERVAL
            ):
                existing.last_seen_at = now
                db.commit()
            return existing

        # New session. Supersede any older active rows for the same sid first
        # (a fresh login on a still-"active" sid).
        if sid:
            for stale in q.filter(UserSession.entra_session_id == sid).all():
                stale.ended_at = now
                stale.ended_reason = "superseded"

        session_row = UserSession(
            user_id=user.id,
            started_at=now,
            last_seen_at=now,
            environment=settings.environment,
            auth_method=auth_method,
            entra_session_id=sid,
            client_fingerprint=fingerprint,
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
            details={"environment": settings.environment, "auth_method": auth_method},
            app_session_id=str(session_row.id),
            commit=False,
        )
        db.commit()
        db.refresh(session_row)
        return session_row
    except Exception as exc:  # noqa: BLE001 - session bookkeeping must never break auth
        db.rollback()
        logger.warning("session establish/touch failed for user=%s: %s", user.id, exc)
        return None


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
    (``ended_reason`` 'idle'). Runs on the scheduler (a 30-minute tick) so no
    authenticated request pays for a lazy per-user sweep. Best-effort.
    """
    try:
        cutoff = datetime.now(UTC) - SESSION_MAX_IDLE
        stale = (
            db.query(UserSession)
            .filter(UserSession.ended_at.is_(None), UserSession.last_seen_at < cutoff)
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
        logger.warning("global idle-session sweep failed: %s", exc)
        return 0


def end_session(db: Session, *, user_id: uuid.UUID, session_id: str | None, reason: str) -> bool:
    """
    Explicit close (logout). Closes the caller's matching active session, or -
    when no session_id is given - every active session for the user. Writes
    one ``auth.session_ended`` audit event per row closed. Best-effort.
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
