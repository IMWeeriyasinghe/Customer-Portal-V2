"""
Session/sign-in audit correction (2.3.0):

  * a trusted newer `auth_time` => a genuine re-authentication (old row closed
    'superseded', new row + auth.session_started event="reauth");
  * the same `auth_time` / no signal => a touch, never a new sign-in;
  * a silent-renewal hint bumps renewal_count and never audits;
  * a hint-only establishment is recorded as "portal_session", NOT a confirmed
    "interactive" sign-in (the SPA header is a hint, not evidence);
  * a claim-backed `auth_time` records "interactive";
  * the global idle sweep audits auth.session_ended (reason 'idle');
  * end_session() with no id closes only the newest open row.
"""
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import Settings
from app.models import User
from app.models.audit import AuditEvent
from app.models.user_session import UserSession
from app.services.user_sessions import (
    SESSION_MAX_IDLE,
    close_all_idle_sessions,
    end_session,
    establish_or_touch_session,
)


def _st() -> Settings:
    return Settings(environment="dev", database_url="sqlite:///:memory:")


@pytest.fixture()
def user(db_session) -> User:
    u = User(
        entra_object_id="ae-oid", email="ae@example.com", email_normalized="ae@example.com",
        display_name="AE", is_portal_admin=True,
    )
    db_session.add(u)
    db_session.commit()
    return u


def _events(db, action: str):
    return db.query(AuditEvent).filter(AuditEvent.action == action).all()


def _establish(db, u, **kw):
    return establish_or_touch_session(
        db, u, settings=_st(), auth_method="entra",
        entra_sid=kw.pop("sid", None), user_agent="UA/1", client_ip="10.0.0.1", **kw,
    )


def test_same_auth_time_is_a_touch_not_a_new_session(db_session, user):
    t = 1_700_000_000
    a = _establish(db_session, user, auth_time=t)
    b = _establish(db_session, user, auth_time=t)
    assert a.id == b.id
    assert len(_events(db_session, "auth.session_started")) == 1


def test_newer_auth_time_is_a_reauth(db_session, user):
    a = _establish(db_session, user, auth_time=1_700_000_000)
    b = _establish(db_session, user, auth_time=1_700_050_000)  # ~14h later
    assert b.id != a.id
    db_session.refresh(a)
    assert a.ended_at is not None and a.ended_reason == "superseded"
    assert b.auth_event == "reauth"
    started = _events(db_session, "auth.session_started")
    assert {e.details.get("event") for e in started} == {"interactive", "reauth"}
    ended = _events(db_session, "auth.session_ended")
    assert any(e.details.get("reason") == "superseded" for e in ended)


def test_renew_hint_bumps_renewal_count_without_a_new_session(db_session, user):
    a = _establish(db_session, user, auth_time=1_700_000_000)
    b = _establish(db_session, user, auth_time=1_700_000_000, auth_event_hint="renew")
    assert a.id == b.id
    db_session.refresh(a)
    assert a.renewal_count == 1
    assert a.auth_event == "renew"
    assert len(_events(db_session, "auth.session_started")) == 1


def test_hint_only_establishment_is_portal_session_not_interactive(db_session, user):
    row = _establish(db_session, user, auth_event_hint="interactive")  # no auth_time, no sid
    assert row.auth_event == "portal_session"
    started = _events(db_session, "auth.session_started")
    assert started[0].details.get("event") == "portal_session"


def test_claim_backed_auth_time_records_interactive(db_session, user):
    row = _establish(db_session, user, auth_time=1_700_000_000)
    assert row.auth_event == "interactive"
    assert _events(db_session, "auth.session_started")[0].details.get("event") == "interactive"


def test_idle_sweep_audits_session_ended_idle(db_session, user):
    stale_at = datetime.now(UTC) - SESSION_MAX_IDLE - timedelta(hours=1)
    db_session.add(
        UserSession(
            user_id=user.id, started_at=stale_at, last_seen_at=stale_at,
            environment="dev", auth_method="dev",
        )
    )
    db_session.commit()
    assert close_all_idle_sessions(db_session) == 1
    ended = _events(db_session, "auth.session_ended")
    assert len(ended) == 1 and ended[0].details.get("reason") == "idle"


def test_end_session_without_id_closes_only_the_newest_open_row(db_session, user):
    now = datetime.now(UTC)
    older = UserSession(
        user_id=user.id, started_at=now - timedelta(hours=2), last_seen_at=now - timedelta(hours=2),
        environment="dev", auth_method="dev",
    )
    newer = UserSession(
        user_id=user.id, started_at=now, last_seen_at=now, environment="dev", auth_method="dev",
    )
    db_session.add_all([older, newer])
    db_session.commit()

    assert end_session(db_session, user_id=user.id, session_id=None, reason="logout") is True
    db_session.refresh(older)
    db_session.refresh(newer)
    assert newer.ended_at is not None and newer.ended_reason == "logout"
    assert older.ended_at is None  # a still-live session elsewhere is untouched
