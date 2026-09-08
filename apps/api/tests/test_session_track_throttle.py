"""
Phase 1 latency work:

  * app/api/deps.py::_track_session throttles the per-request application-session
    establish/touch process-locally, so the ~10-request Management fan-out no
    longer re-runs it on every call;
  * the global idle sweep (close_all_idle_sessions) moved off the request path
    onto the scheduler.
"""
from datetime import UTC, datetime, timedelta

import app.api.deps as deps_mod
from app.core.config import Settings
from app.models import User
from app.models.user_session import UserSession
from app.services.user_sessions import SESSION_MAX_IDLE, close_all_idle_sessions


def _dev_settings(**over) -> Settings:
    return Settings(environment="dev", database_url="sqlite:///:memory:", **over)


def _mk_user(db, email):
    u = User(
        entra_object_id=f"oid-{email}", email=email, email_normalized=email,
        display_name=email, is_portal_admin=True,
    )
    db.add(u)
    db.commit()
    return u


def test_track_session_is_throttled_within_the_window(db_session, monkeypatch):
    user = _mk_user(db_session, "throttle@example.com")
    calls = {"n": 0}

    # Return a real row so _track_session records the throttle entry.
    def _establish_then_count(db, u, **kw):
        calls["n"] += 1
        row = UserSession(
            user_id=u.id, started_at=datetime.now(UTC), last_seen_at=datetime.now(UTC),
            environment="dev", auth_method="dev",
        )
        db.add(row)
        db.commit()
        return row

    monkeypatch.setattr(deps_mod, "establish_or_touch_session", _establish_then_count)
    st = _dev_settings()  # throttle default 600s

    deps_mod._track_session(db_session, user, settings=st, auth_method="dev", sid=None, request=None)
    deps_mod._track_session(db_session, user, settings=st, auth_method="dev", sid=None, request=None)
    deps_mod._track_session(db_session, user, settings=st, auth_method="dev", sid=None, request=None)

    assert calls["n"] == 1  # 2nd and 3rd calls skipped by the throttle


def test_track_session_throttle_disabled_runs_every_time(db_session, monkeypatch):
    user = _mk_user(db_session, "nothrottle@example.com")
    calls = {"n": 0}

    def _establish(db, u, **kw):
        calls["n"] += 1
        return UserSession(
            user_id=u.id, started_at=datetime.now(UTC), last_seen_at=datetime.now(UTC),
            environment="dev", auth_method="dev",
        )

    monkeypatch.setattr(deps_mod, "establish_or_touch_session", _establish)
    st = _dev_settings(session_track_request_throttle_seconds=0)

    deps_mod._track_session(db_session, user, settings=st, auth_method="dev", sid=None, request=None)
    deps_mod._track_session(db_session, user, settings=st, auth_method="dev", sid=None, request=None)
    assert calls["n"] == 2


def test_track_session_no_longer_runs_a_per_request_idle_sweep(db_session, monkeypatch):
    user = _mk_user(db_session, "nosweep@example.com")
    swept = {"n": 0}
    monkeypatch.setattr(
        "app.services.user_sessions.close_idle_sessions_for_user",
        lambda *a, **k: swept.__setitem__("n", swept["n"] + 1),
    )
    monkeypatch.setattr(deps_mod, "establish_or_touch_session", lambda *a, **k: None)
    deps_mod._track_session(
        db_session, user, settings=_dev_settings(), auth_method="dev", sid=None, request=None
    )
    assert swept["n"] == 0


def test_close_all_idle_sessions_closes_every_users_stale_rows(db_session):
    stale_at = datetime.now(UTC) - SESSION_MAX_IDLE - timedelta(hours=1)
    fresh_at = datetime.now(UTC)
    for i in range(3):
        u = _mk_user(db_session, f"idle{i}@example.com")
        db_session.add(
            UserSession(
                user_id=u.id, started_at=stale_at, last_seen_at=stale_at,
                environment="dev", auth_method="dev",
            )
        )
    active_user = _mk_user(db_session, "active@example.com")
    db_session.add(
        UserSession(
            user_id=active_user.id, started_at=fresh_at, last_seen_at=fresh_at,
            environment="dev", auth_method="dev",
        )
    )
    db_session.commit()

    closed = close_all_idle_sessions(db_session)
    assert closed == 3

    still_open = db_session.query(UserSession).filter(UserSession.ended_at.is_(None)).all()
    assert len(still_open) == 1
    assert still_open[0].user_id == active_user.id
    idle_rows = db_session.query(UserSession).filter(UserSession.ended_reason == "idle").all()
    assert len(idle_rows) == 3
