"""
Application-session auditing (Phase 6).

One row per application session (not per request). Establishment writes
auth.session_started once; multiple "logins" on the same Entra sid / same
fingerprint reuse the row; last_seen_at is throttled; logout writes
auth.session_ended; the lazy idle sweep closes a stale row; get_current_user
(dev-auth path) drives all of it best-effort and a bookkeeping failure never
breaks auth.
"""
from datetime import UTC, datetime, timedelta

import pytest

from app.api.deps import get_current_user
from app.core.config import Settings
from app.models import User
from app.models.audit import AuditEvent
from app.models.user_session import UserSession
from app.services.user_sessions import (
    SESSION_MAX_IDLE,
    SESSION_TOUCH_INTERVAL,
    close_idle_sessions_for_user,
    end_session,
    establish_or_touch_session,
)


def _dev_settings() -> Settings:
    return Settings(environment="dev", database_url="sqlite:///:memory:")


@pytest.fixture()
def user(db_session) -> User:
    u = User(
        entra_object_id="sess-oid",
        email="sess@example.com",
        email_normalized="sess@example.com",
        display_name="Sess User",
        is_portal_admin=True,
    )
    db_session.add(u)
    db_session.commit()
    return u


def _events(db, action: str) -> list[AuditEvent]:
    return db.query(AuditEvent).filter(AuditEvent.action == action).all()


def test_first_establishment_creates_one_row_and_one_audit_event(db_session, user):
    s = establish_or_touch_session(
        db_session, user, settings=_dev_settings(), auth_method="entra",
        entra_sid="sid-abc", user_agent="UA/1.0", client_ip="203.0.113.9",
    )
    assert s is not None
    assert db_session.query(UserSession).count() == 1
    assert s.entra_session_id == "sid-abc"
    assert s.ended_at is None
    started = _events(db_session, "auth.session_started")
    assert len(started) == 1
    assert started[0].app_session_id == str(s.id)
    assert "user_agent" not in started[0].details  # no raw PII in the audit detail


def test_same_sid_across_tabs_reuses_the_row_and_throttles_touch(db_session, user):
    st = _dev_settings()

    def _naive(dt):
        return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt

    s1 = establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-xyz",
        user_agent="UA", client_ip="203.0.113.1",
    )
    # a second call moments later (different tab, same sid) - same row, no touch
    s2 = establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-xyz",
        user_agent="UA", client_ip="203.0.113.1",
    )
    assert s2.id == s1.id
    assert db_session.query(UserSession).count() == 1
    assert len(_events(db_session, "auth.session_started")) == 1

    # force the throttle window open -> touch updates last_seen_at
    stale_ts = datetime.now(UTC) - SESSION_TOUCH_INTERVAL - timedelta(minutes=1)
    s2.last_seen_at = stale_ts
    db_session.commit()
    s3 = establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-xyz",
        user_agent="UA", client_ip="203.0.113.1",
    )
    assert s3.id == s1.id
    assert _naive(s3.last_seen_at) > _naive(stale_ts)


def test_different_sid_starts_a_second_session(db_session, user):
    st = _dev_settings()
    establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-1",
        user_agent="UA", client_ip="203.0.113.1",
    )
    establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-2",
        user_agent="UA", client_ip="203.0.113.1",
    )
    assert db_session.query(UserSession).count() == 2
    assert len(_events(db_session, "auth.session_started")) == 2


def test_no_sid_dedupes_on_fingerprint_within_window(db_session, user):
    st = _dev_settings()
    s1 = establish_or_touch_session(
        db_session, user, settings=st, auth_method="dev", entra_sid=None,
        user_agent="Mozilla/5.0 X", client_ip="198.51.100.4",
    )
    s2 = establish_or_touch_session(
        db_session, user, settings=st, auth_method="dev", entra_sid=None,
        user_agent="Mozilla/5.0 X", client_ip="198.51.100.4",
    )
    assert s2.id == s1.id
    assert db_session.query(UserSession).count() == 1


def test_idle_sweep_closes_stale_sessions(db_session, user):
    st = _dev_settings()
    s = establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-old",
        user_agent="UA", client_ip="203.0.113.1",
    )
    s.last_seen_at = datetime.now(UTC) - SESSION_MAX_IDLE - timedelta(hours=1)
    db_session.commit()

    closed = close_idle_sessions_for_user(db_session, user.id)
    assert closed == 1
    db_session.refresh(s)
    assert s.ended_at is not None
    assert s.ended_reason == "idle"


def test_end_session_logout_writes_audit(db_session, user):
    st = _dev_settings()
    s = establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid-lo",
        user_agent="UA", client_ip="203.0.113.1",
    )
    ok = end_session(db_session, user_id=user.id, session_id=str(s.id), reason="logout")
    assert ok is True
    db_session.refresh(s)
    assert s.ended_at is not None and s.ended_reason == "logout"
    ended = _events(db_session, "auth.session_ended")
    assert len(ended) == 1 and ended[0].details["reason"] == "logout"


def test_disabled_flag_is_a_noop(db_session, user):
    st = Settings(environment="dev", database_url="sqlite:///:memory:", session_audit_enabled=False)
    s = establish_or_touch_session(
        db_session, user, settings=st, auth_method="entra", entra_sid="sid",
        user_agent="UA", client_ip="203.0.113.1",
    )
    assert s is None
    assert db_session.query(UserSession).count() == 0


def test_get_current_user_dev_path_establishes_a_session(db_session, user):
    """The dev-auth path drives establishment end-to-end."""
    resolved = get_current_user(
        request=None,
        authorization=None,
        dev_user_email="sess@example.com",
        db=db_session,
        settings=_dev_settings(),
    )
    assert resolved.id == user.id
    assert db_session.query(UserSession).filter(UserSession.user_id == user.id).count() == 1
    assert len(_events(db_session, "auth.session_started")) == 1


def test_deactivated_account_writes_login_failed(db_session):
    from fastapi import HTTPException

    u = User(
        entra_object_id="dead-oid", email="dead@example.com", email_normalized="dead@example.com",
        display_name="Dead", is_active=False,
    )
    db_session.add(u)
    db_session.commit()

    with pytest.raises(HTTPException) as exc:
        get_current_user(
            request=None, authorization=None, dev_user_email="dead@example.com",
            db=db_session, settings=_dev_settings(),
        )
    assert exc.value.status_code == 401
    failed = _events(db_session, "auth.login_failed")
    assert len(failed) == 1 and failed[0].details["reason"] == "account_deactivated"


def test_session_write_failure_never_breaks_auth(db_session, user, monkeypatch):
    import app.api.deps as deps_mod

    def _boom(*a, **k):
        raise RuntimeError("simulated session store outage")

    monkeypatch.setattr(deps_mod, "establish_or_touch_session", _boom)
    # _track_session swallows it; get_current_user still returns the user
    resolved = get_current_user(
        request=None, authorization=None, dev_user_email="sess@example.com",
        db=db_session, settings=_dev_settings(),
    )
    assert resolved.id == user.id
