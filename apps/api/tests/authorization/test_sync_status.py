"""
v2.29.0 (CP-01): GET /admin/sync-status - the Data Synchronisation overview.
Schedule description / next run are derived from the same cron settings the
scheduler uses (incl. its invalid-value fallback); run summaries are DB-only.
"""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import Settings
from app.models.sync import SOURCE_MANUAL, SOURCE_SCHEDULED, SyncLock, SyncRun
from app.services.scheduler import build_bamboo_sync_trigger, resolve_bamboo_sync_schedule
from app.services.sync.schedule_status import compute_sync_status, describe_schedule

NOW = datetime(2026, 12, 11, 13, 7, 41, tzinfo=UTC)


def _settings(**over) -> Settings:
    base = dict(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_company_domain="tenant", bamboo_api_key="irrelevant",
        bamboo_sync_scheduler_enabled=True, enable_bamboo_sync_writes=True,
    )
    base.update(over)
    return Settings(**base)


def _run(db, *, started, status="SUCCESS", mode="LIVE", source=SOURCE_SCHEDULED, minutes=2, error=""):
    run = SyncRun(
        correlation_id=uuid.uuid4().hex, status=status, mode=mode, source=source,
        started_at=started, completed_at=None if status == "RUNNING" else started + timedelta(minutes=minutes),
        step_results={}, sanitized_error=error,
    )
    db.add(run)
    db.commit()
    return run


def _describe(**over):
    trigger, *_ = resolve_bamboo_sync_schedule(_settings(**over))
    return describe_schedule(trigger)


# --- schedule description / next run --------------------------------------

def test_uat_six_hourly_description_and_next_run(seeded):
    assert _describe() == "Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC"
    status = compute_sync_status(seeded["db"], _settings(), now=NOW)
    assert status["next_run_at"] == "2026-12-11T18:00:00Z"
    assert status["previous_scheduled_at"] == "2026-12-11T12:00:00Z"
    assert status["now"] == "2026-12-11T13:07:41Z"
    assert (status["cron_hour"], status["cron_minute"], status["timezone"]) == ("0,6,12,18", "0", "UTC")


def test_prod_every_thirty_minutes(seeded):
    over = dict(bamboo_sync_cron_hour="*", bamboo_sync_cron_minute="0,30")
    assert _describe(**over) == "Every 30 minutes"
    status = compute_sync_status(seeded["db"], _settings(**over), now=NOW)
    assert status["next_run_at"] == "2026-12-11T13:30:00Z"
    assert status["schedule_description"] == "Every 30 minutes"


def test_other_descriptions():
    assert _describe(bamboo_sync_cron_hour="3", bamboo_sync_cron_minute="15") == "Daily at 03:15 UTC"
    assert _describe(bamboo_sync_cron_hour="*", bamboo_sync_cron_minute="0") == "Every hour (UTC)"
    assert (
        _describe(bamboo_sync_cron_hour="1,9", bamboo_sync_cron_minute="0")
        == "2 times a day at 01:00 and 09:00 UTC"
    )
    assert (
        _describe(bamboo_sync_cron_hour="*", bamboo_sync_cron_minute="15,45")
        == "Every 30 minutes (from :15 past the hour)"
    )


def test_next_run_crosses_midnight_utc(seeded):
    late = datetime(2026, 12, 31, 18, 30, tzinfo=UTC)
    status = compute_sync_status(seeded["db"], _settings(), now=late)
    assert status["next_run_at"] == "2027-01-01T00:00:00Z"
    early = datetime(2027, 1, 1, 0, 20, tzinfo=UTC)
    prod = _settings(bamboo_sync_cron_hour="*", bamboo_sync_cron_minute="0,30")
    assert compute_sync_status(seeded["db"], prod, now=datetime(2026, 12, 31, 23, 45, tzinfo=UTC))[
        "next_run_at"
    ] == ("2027-01-01T00:00:00Z")
    # previous slot looks back across midnight too
    assert compute_sync_status(seeded["db"], _settings(bamboo_sync_cron_hour="18"), now=early)[
        "previous_scheduled_at"
    ] == "2026-12-31T18:00:00Z"


def test_invalid_config_uses_the_scheduler_fallback(seeded):
    bad = _settings(bamboo_sync_cron_hour="25", bamboo_sync_cron_minute="every-half-hour")
    # one source of truth with the scheduler itself
    _, hour, minute = build_bamboo_sync_trigger(bad)
    status = compute_sync_status(seeded["db"], bad, now=NOW)
    assert (status["cron_hour"], status["cron_minute"]) == (hour, minute) == ("0,6,12,18", "0")
    assert status["config_fallback"] is True
    assert status["schedule_description"] == "Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC"
    assert status["next_run_at"] == "2026-12-11T18:00:00Z"


def test_paused(seeded):
    status = compute_sync_status(seeded["db"], _settings(bamboo_sync_scheduler_enabled=False), now=NOW)
    assert status["scheduler_enabled"] is False
    assert status["scheduler_status"] == "paused"
    assert status["schedule_description"] == "Automatic synchronisation paused"
    assert status["next_run_at"] is None
    assert status["delayed"] is False
    assert status["state"] == "paused"


def test_enabled_without_bamboo_credentials_is_not_configured(seeded):
    status = compute_sync_status(seeded["db"], _settings(bamboo_api_key=""), now=NOW)
    assert status["scheduler_status"] == "not_configured"
    assert status["next_run_at"] is None


def test_scheduled_mode_reflects_write_flag(seeded):
    assert compute_sync_status(seeded["db"], _settings(enable_bamboo_sync_writes=False), now=NOW)[
        "scheduled_mode"
    ] == "DRY_RUN"


# --- run semantics -----------------------------------------------------------

def test_dry_run_is_never_a_successful_refresh(seeded):
    db = seeded["db"]
    live = _run(db, started=NOW - timedelta(hours=7), minutes=3)
    dry = _run(db, started=NOW - timedelta(hours=1, minutes=7), mode="DRY_RUN", source=SOURCE_SCHEDULED)
    status = compute_sync_status(db, _settings(), now=NOW)
    assert status["last_successful_refresh"]["id"] == str(live.id)
    assert status["last_dry_run"]["id"] == str(dry.id)
    assert status["last_attempt"]["id"] == str(dry.id)
    assert status["last_duration_seconds"] == 120
    assert status["last_outcome"] == "SUCCESS"
    assert status["state"] == "ok"


def test_only_dry_runs_means_no_refresh_yet(seeded):
    db = seeded["db"]
    _run(db, started=NOW - timedelta(hours=1, minutes=7), mode="DRY_RUN")
    assert compute_sync_status(db, _settings(), now=NOW)["last_successful_refresh"] is None


def test_running_from_sync_runs_row_and_from_lock(seeded):
    db = seeded["db"]
    _run(db, started=NOW - timedelta(hours=1, minutes=7))
    current = _run(db, started=NOW - timedelta(minutes=3), status="RUNNING", source=SOURCE_MANUAL)
    status = compute_sync_status(db, _settings(), now=NOW)
    assert status["running"] is True and status["state"] == "running"
    assert status["current_run"]["id"] == str(current.id)

    current.status = "SUCCESS"
    current.completed_at = NOW
    db.add(SyncLock(id="bamboo_sync", locked_at=NOW - timedelta(minutes=1), locked_by="scheduled:123:abcdef"))
    db.commit()
    status = compute_sync_status(db, _settings(), now=NOW)
    assert status["running"] is True and status["lock_held"] is True
    assert status["lock_holder"] == "scheduled"
    assert "abcdef" not in str(status)  # the ownership token never leaks


def test_stale_running_row_and_stale_lock_are_not_running(seeded):
    db = seeded["db"]
    _run(db, started=NOW - timedelta(hours=1, minutes=7))
    _run(db, started=NOW - timedelta(hours=5), status="RUNNING")
    db.add(SyncLock(id="bamboo_sync", locked_at=NOW - timedelta(hours=2), locked_by="manual:x:y"))
    db.commit()
    status = compute_sync_status(db, _settings(), now=NOW)
    assert status["running"] is False and status["lock_held"] is False


def test_failed_last_run(seeded):
    db = seeded["db"]
    _run(db, started=NOW - timedelta(hours=7))
    _run(db, started=NOW - timedelta(hours=1, minutes=7), status="FAILED", error="BambooHR timeout")
    status = compute_sync_status(db, _settings(), now=NOW)
    assert status["state"] == "failed"
    assert status["last_outcome"] == "FAILED"
    # v2.30.0: a fixed display-safe summary, not the stored text.
    assert status["last_failure"]["error_preview"] == "BambooHR request timed out"
    assert status["last_successful_refresh"]["started_at"] == "2026-12-11T06:07:41Z"


def test_delayed_when_slot_passed_without_a_scheduled_run(seeded):
    db = seeded["db"]
    _run(db, started=datetime(2026, 12, 11, 6, 0, 2, tzinfo=UTC))  # the 06:00 slot ran; 12:00 did not
    _run(db, started=NOW - timedelta(minutes=30), source=SOURCE_MANUAL)  # manual runs do not satisfy a slot
    status = compute_sync_status(db, _settings(), now=NOW)
    assert status["delayed"] is True and status["state"] == "delayed"


def test_not_delayed_within_grace_or_when_slot_ran(seeded):
    db = seeded["db"]
    _run(db, started=datetime(2026, 12, 11, 6, 0, 2, tzinfo=UTC))
    within_grace = datetime(2026, 12, 11, 12, 10, tzinfo=UTC)
    assert compute_sync_status(db, _settings(), now=within_grace)["delayed"] is False
    _run(db, started=datetime(2026, 12, 11, 12, 0, 1, tzinfo=UTC))
    assert compute_sync_status(db, _settings(), now=NOW)["delayed"] is False


# --- endpoint / permissions --------------------------------------------------

@pytest.fixture
def configured(monkeypatch):
    import app.api.v1.admin as admin_module
    from app.main import app

    app.dependency_overrides[admin_module.get_settings] = lambda: _settings()
    yield


def test_endpoint_contract_for_admin(client_factory, configured):
    resp = client_factory("admin").get("/api/v1/admin/sync-status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["scheduler_status"] == "active"
    assert body["now"].endswith("Z") and body["next_run_at"].endswith("Z")
    assert resp.headers["cache-control"] == "private, no-store"


def test_endpoint_403_without_permission_and_401_anonymous(client_factory, configured):
    assert client_factory("client_user_a").get("/api/v1/admin/sync-status").status_code == 403
    assert client_factory(None).get("/api/v1/admin/sync-status").status_code == 401


def test_endpoint_readable_during_view_as(client_factory, seeded, configured):
    """Read-only admin routes follow the existing rule: gated on the real
    actor's own permission, not blocked by an active View-As session."""
    admin = client_factory("admin")
    started = admin.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["client_user_a"].id), "reason": "UAT verification"},
    )
    assert started.status_code == 201, started.text
    key = started.json()["session_key"]
    assert admin.get("/api/v1/admin/sync-status", headers={"X-View-As-Session": key}).status_code == 200
    # ...while a manual sync (a write) stays refused during View-As.
    assert admin.post(
        "/api/v1/admin/sync-runs", json={"dry_run": True}, headers={"X-View-As-Session": key}
    ).status_code == 403
