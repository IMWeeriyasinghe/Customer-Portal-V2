"""
app/services/scheduler.py's run_scheduled_sync - the function APScheduler
calls every N hours. Tested by calling it directly (never actually
starting/waiting on a real scheduler) with app.services.scheduler's own
module-level SessionLocal/get_settings monkeypatched to point at an
isolated in-memory test database, exactly the way the real function is
wired to the app's real database in production.
"""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.services.scheduler as scheduler_module
from app.core.config import Settings as _Settings
from app.core.db import Base
from app.models.sync import SyncRun
from app.models.user import User
from app.services.sync.lock import try_acquire_sync_lock
from app.services.sync.orchestrator import SyncInput


def Settings(**kwargs):  # drop-in for the Settings class in these tests
    """Settings built ONLY from the arguments given: never from a developer's
    apps/api/.env (which differs per machine and is absent in CI)."""
    return _Settings(_env_file=None, **kwargs)


def _transient_db_error() -> DBAPIError:
    return DBAPIError(
        "statement", {},
        Exception(
            "('40613', \"[40613] Database 'x' is not currently available. "
            "Please retry the connection later.\")"
        ),
    )


def _non_transient_db_error() -> DBAPIError:
    return DBAPIError("statement", {}, Exception("('28000', \"[28000] Login failed for user 'x'. (18456)\")"))


def _make_test_session_factory():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


class _FakeClient:
    def __init__(self, **kwargs):
        pass

    def close(self):
        pass


def test_scheduled_sync_defaults_to_dry_run_when_writes_disabled(monkeypatch):
    """
    MODE_DRY_RUN rolls back its whole transaction, including the SyncRun
    row itself - by design, a dry run never persists anything (see
    orchestrator.py's module docstring). So the observable proof here is
    that build_sync_input actually ran (the dry run was attempted) and
    that nothing landed in the database - not a persisted SyncRun row.
    """
    session_factory, engine = _make_test_session_factory()
    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
            enable_bamboo_sync_writes=False,
        ),
    )
    monkeypatch.setattr(scheduler_module, "BambooHRClient", _FakeClient)

    build_sync_input_calls = []

    def _fake_build_sync_input(client, db):
        build_sync_input_calls.append(True)
        return SyncInput(client_rows=[{"name": "New Co", "source_key": "new-co"}]), object()

    monkeypatch.setattr(scheduler_module, "build_sync_input", _fake_build_sync_input)

    scheduler_module.run_scheduled_sync()

    assert build_sync_input_calls == [True]

    check_db = session_factory()
    assert check_db.query(SyncRun).count() == 0
    check_db.close()
    engine.dispose()


def test_scheduled_sync_runs_live_and_resolves_sole_admin_when_writes_enabled(monkeypatch):
    session_factory, engine = _make_test_session_factory()
    seed_db = session_factory()
    admin = User(
        entra_object_id="admin-oid", email="admin@example.com",
        email_normalized="admin@example.com", is_portal_admin=True,
    )
    seed_db.add(admin)
    seed_db.commit()
    admin_id = admin.id
    seed_db.close()

    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
            enable_bamboo_sync_writes=True,
        ),
    )
    monkeypatch.setattr(scheduler_module, "BambooHRClient", _FakeClient)

    captured_sync_input = {}

    def _fake_build_sync_input(client, db):
        sync_input = SyncInput(client_rows=[{"name": "New Co", "source_key": "new-co"}])
        captured_sync_input["value"] = sync_input
        return sync_input, object()

    monkeypatch.setattr(scheduler_module, "build_sync_input", _fake_build_sync_input)

    scheduler_module.run_scheduled_sync()

    assert captured_sync_input["value"].actor_user_id == admin_id

    check_db = session_factory()
    runs = check_db.query(SyncRun).all()
    assert len(runs) == 1
    assert runs[0].source == "scheduled"
    assert runs[0].mode == "LIVE"
    check_db.close()
    engine.dispose()


def test_scheduled_sync_skips_when_lock_already_held(monkeypatch):
    session_factory, engine = _make_test_session_factory()
    lock_db = session_factory()
    assert try_acquire_sync_lock(lock_db, holder="another-run")

    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
        ),
    )

    def _unexpectedly_called(client, db):
        raise AssertionError("build_sync_input must not be called when the lock is already held")

    monkeypatch.setattr(scheduler_module, "build_sync_input", _unexpectedly_called)

    scheduler_module.run_scheduled_sync()  # must return quietly, not raise

    check_db = session_factory()
    assert check_db.query(SyncRun).count() == 0
    check_db.close()
    lock_db.close()
    engine.dispose()


def test_scheduled_sync_skips_when_bamboo_not_configured(monkeypatch):
    session_factory, engine = _make_test_session_factory()
    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="", bamboo_api_key="",
        ),
    )

    def _unexpectedly_called(client, db):
        raise AssertionError("build_sync_input must not be called when BambooHR isn't configured")

    monkeypatch.setattr(scheduler_module, "build_sync_input", _unexpectedly_called)

    scheduler_module.run_scheduled_sync()  # must return quietly, not raise

    check_db = session_factory()
    assert check_db.query(SyncRun).count() == 0
    check_db.close()
    engine.dispose()


# ---------------------------------------------------------------------------
# DB-resume retry integration (app/services/sync/db_retry.py wired into
# run_scheduled_sync's DB session/lock-acquisition step)
# ---------------------------------------------------------------------------


def test_scheduled_sync_retries_transient_db_error_then_continues(monkeypatch):
    """
    A 40613 on the first two lock-acquisition attempts must be retried
    (no sleep, so the test stays fast) and, once the third attempt
    succeeds, the sync proceeds exactly as if there had been no failure -
    one SyncRun row, not a duplicate for each retried attempt.
    """
    session_factory, engine = _make_test_session_factory()
    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
            enable_bamboo_sync_writes=True,  # asserts a persisted (LIVE) SyncRun row
        ),
    )
    monkeypatch.setattr(scheduler_module, "BambooHRClient", _FakeClient)

    real_try_acquire = try_acquire_sync_lock
    attempts = {"n": 0}
    closed_sessions = []

    def _flaky_try_acquire(db, *, holder):
        attempts["n"] += 1
        if attempts["n"] <= 2:
            real_close = db.close

            def _tracking_close():
                closed_sessions.append(db)
                real_close()

            db.close = _tracking_close
            raise _transient_db_error()
        return real_try_acquire(db, holder=holder)

    monkeypatch.setattr(scheduler_module, "try_acquire_sync_lock", _flaky_try_acquire)

    def _fake_build_sync_input(client, db):
        return SyncInput(client_rows=[{"name": "New Co", "source_key": "new-co"}]), object()

    monkeypatch.setattr(scheduler_module, "build_sync_input", _fake_build_sync_input)

    scheduler_module.run_scheduled_sync()

    assert attempts["n"] == 3
    # The two failed attempts' sessions were closed before retrying (no leak).
    assert len(closed_sessions) == 2

    check_db = session_factory()
    runs = check_db.query(SyncRun).all()
    assert len(runs) == 1  # not one row per retried attempt
    check_db.close()
    engine.dispose()


def test_scheduled_sync_retry_exhaustion_fails_safely(monkeypatch, caplog):
    """
    Every attempt hitting the transient error must not raise out of
    run_scheduled_sync (APScheduler must never see an exception here),
    must not create a SyncRun row (no DB connection ever succeeded, so
    none can be written), and must log the failure clearly.
    """
    session_factory, engine = _make_test_session_factory()
    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
        ),
    )

    def _always_flaky_try_acquire(db, *, holder):
        raise _transient_db_error()

    monkeypatch.setattr(scheduler_module, "try_acquire_sync_lock", _always_flaky_try_acquire)

    def _unexpectedly_called(client, db):
        raise AssertionError("build_sync_input must not be called when the lock could never be acquired")

    monkeypatch.setattr(scheduler_module, "build_sync_input", _unexpectedly_called)

    with caplog.at_level("ERROR"):
        scheduler_module.run_scheduled_sync()  # must not raise

    assert any("retries exhausted" in r.message for r in caplog.records)

    check_db = session_factory()
    assert check_db.query(SyncRun).count() == 0
    check_db.close()
    engine.dispose()


def test_scheduled_sync_does_not_retry_non_transient_db_error(monkeypatch):
    """A non-transient DBAPIError (e.g. an auth failure) must fail on the first attempt, never retried."""
    session_factory, engine = _make_test_session_factory()
    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
        ),
    )

    attempts = {"n": 0}

    def _broken_try_acquire(db, *, holder):
        attempts["n"] += 1
        raise _non_transient_db_error()

    monkeypatch.setattr(scheduler_module, "try_acquire_sync_lock", _broken_try_acquire)

    scheduler_module.run_scheduled_sync()  # must not raise, must not retry

    assert attempts["n"] == 1
    check_db = session_factory()
    assert check_db.query(SyncRun).count() == 0
    check_db.close()
    engine.dispose()


def test_scheduled_sync_after_a_failed_tick_still_works_on_the_next_call(monkeypatch):
    """
    Proves the job function itself is stateless/reusable across ticks:
    calling run_scheduled_sync again after a failure runs a normal,
    successful sync - nothing about the previous failure wedges it.
    """
    session_factory, engine = _make_test_session_factory()
    monkeypatch.setattr(scheduler_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        scheduler_module,
        "get_settings",
        lambda: Settings(
            environment="test", database_url="sqlite:///:memory:",
            bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
            enable_bamboo_sync_writes=True,  # asserts a persisted (LIVE) SyncRun row
        ),
    )
    monkeypatch.setattr(scheduler_module, "BambooHRClient", _FakeClient)

    def _always_flaky_try_acquire(db, *, holder):
        raise _transient_db_error()

    monkeypatch.setattr(scheduler_module, "try_acquire_sync_lock", _always_flaky_try_acquire)
    scheduler_module.run_scheduled_sync()  # tick 1: fails safely

    monkeypatch.setattr(scheduler_module, "try_acquire_sync_lock", try_acquire_sync_lock)

    def _fake_build_sync_input(client, db):
        return SyncInput(client_rows=[{"name": "New Co", "source_key": "new-co"}]), object()

    monkeypatch.setattr(scheduler_module, "build_sync_input", _fake_build_sync_input)
    scheduler_module.run_scheduled_sync()  # tick 2: succeeds normally

    check_db = session_factory()
    assert check_db.query(SyncRun).count() == 1
    check_db.close()
    engine.dispose()


# ---------------------------------------------------------------------------
# Scheduler lifecycle (start_scheduler/shutdown_scheduler)
# ---------------------------------------------------------------------------


@pytest.fixture()
def _started_scheduler_guard():
    """
    Only used by the start_scheduler lifecycle tests below - resets the
    module-level singleton before and after, so start_scheduler's
    "already started" branch never leaks between tests.
    """
    scheduler_module.shutdown_scheduler()
    yield
    scheduler_module.shutdown_scheduler()


@pytest.fixture()
def _stub_job_body(monkeypatch):
    """
    Only used by the start_scheduler lifecycle tests below - neuters
    run_scheduled_sync itself: start_scheduler's next_run_time=now() means
    a real BackgroundScheduler fires the job almost immediately on a
    background thread. The real run_scheduled_sync would call the REAL,
    un-mocked get_settings() (this repo's .env carries real BambooHR
    credentials and points at the real local dev.db) - these tests only
    care about job registration/metadata, never about a job actually
    executing, so the job body itself must be a safe no-op here. Deliberately
    NOT autouse - every other test in this module calls run_scheduled_sync
    directly and must exercise the real function.
    """
    monkeypatch.setattr(scheduler_module, "run_scheduled_sync", lambda: None)


def test_start_scheduler_still_starts_when_bamboo_disabled(_started_scheduler_guard, _stub_job_body):
    settings = Settings(
        environment="test", database_url="sqlite:///:memory:", bamboo_sync_scheduler_enabled=False
    )
    scheduler_module.start_scheduler(settings)
    assert scheduler_module._scheduler is not None
    job_ids = {j.id for j in scheduler_module._scheduler.get_jobs()}
    assert scheduler_module.JOB_ID not in job_ids
    assert scheduler_module.MERCH_HUBSPOT_SYNC_JOB_ID in job_ids
    assert scheduler_module.MERCH_NOTIFICATION_JOB_ID in job_ids


def test_start_scheduler_registers_bamboo_plus_merch_jobs(_started_scheduler_guard, _stub_job_body):
    settings = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_sync_scheduler_enabled=True,
    )
    scheduler_module.start_scheduler(settings)

    jobs = scheduler_module._scheduler.get_jobs()
    job_ids = {j.id for j in jobs}
    assert scheduler_module.JOB_ID in job_ids
    assert scheduler_module.MERCH_HUBSPOT_SYNC_JOB_ID in job_ids
    assert scheduler_module.MERCH_NOTIFICATION_JOB_ID in job_ids
    assert scheduler_module.LEAVE_APPROVAL_NOTIFICATION_JOB_ID in job_ids
    assert len(jobs) == 4
    job = next(j for j in jobs if j.id == scheduler_module.JOB_ID)
    assert isinstance(job.trigger, CronTrigger)
    fields = {f.name: str(f) for f in job.trigger.fields}
    assert fields["hour"] == "0,6,12,18"
    assert fields["minute"] == "0"
    assert str(job.trigger.timezone) == "UTC"
    assert job.max_instances == 1
    assert job.coalesce is True


def test_start_scheduler_does_not_fire_immediately_on_startup(_started_scheduler_guard, _stub_job_body):
    """
    The whole point of this hardening pass: starting/restarting the API
    must never fire a sync right away - only IntervalTrigger's
    next_run_time=datetime.now(UTC) override did that, and it's gone.
    CronTrigger computes the next matching fixed slot from "now", which
    (outside of the one-second window exactly on a boundary) is always in
    the future.
    """
    settings = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_sync_scheduler_enabled=True,
    )
    before = datetime.now(UTC)
    scheduler_module.start_scheduler(settings)
    job = scheduler_module._scheduler.get_job(scheduler_module.JOB_ID)

    assert job.next_run_time is not None
    assert job.next_run_time > before


def test_cron_trigger_next_fire_time_always_lands_on_a_fixed_utc_boundary():
    """
    Restarting at an arbitrary moment (e.g. 03:20 UTC) must wait for the
    next fixed slot, never fire early, and never reset the cycle's phase
    to the restart moment. Exercised directly against the trigger's own
    get_next_fire_time() with several synthetic "now" values so this
    doesn't depend on real wall-clock time.
    """
    trigger = CronTrigger(hour="0,6,12,18", minute=0, timezone=ZoneInfo("UTC"))
    tz = ZoneInfo("UTC")

    cases = [
        (datetime(2026, 8, 24, 3, 20, tzinfo=tz), datetime(2026, 8, 24, 6, 0, tzinfo=tz)),
        (datetime(2026, 8, 24, 0, 0, 1, tzinfo=tz), datetime(2026, 8, 24, 6, 0, tzinfo=tz)),
        (datetime(2026, 8, 24, 23, 59, tzinfo=tz), datetime(2026, 8, 25, 0, 0, tzinfo=tz)),
        (datetime(2026, 8, 24, 6, 0, tzinfo=tz), datetime(2026, 8, 24, 6, 0, tzinfo=tz)),
    ]
    for now, expected in cases:
        next_fire = trigger.get_next_fire_time(None, now)
        assert next_fire == expected
        assert next_fire.hour in (0, 6, 12, 18)
        assert next_fire.minute == 0


def test_start_scheduler_with_sync_and_idle_sweep_registers_exactly_two_jobs(
    _started_scheduler_guard, _stub_job_body
):
    """
    The deployed Dev/UAT/Prod config sets BOTH BAMBOO_SYNC_SCHEDULER_ENABLED
    and SESSION_IDLE_SWEEP_ENABLED. Regression guard: start_scheduler must
    register the sync job + the idle-session sweep exactly once each and
    NOT raise apscheduler ConflictingIdError (the idle-sweep add_job used to
    run twice in this branch).
    """
    settings = Settings(
        environment="test",
        database_url="sqlite:///:memory:",
        bamboo_sync_scheduler_enabled=True,
        session_idle_sweep_enabled=True,
    )
    scheduler_module.start_scheduler(settings)  # must not raise

    job_ids = {j.id for j in scheduler_module._scheduler.get_jobs()}
    assert job_ids >= {
        scheduler_module.JOB_ID,
        scheduler_module.IDLE_SESSION_JOB_ID,
        scheduler_module.MERCH_HUBSPOT_SYNC_JOB_ID,
        scheduler_module.MERCH_NOTIFICATION_JOB_ID,
    }


def test_start_scheduler_idle_sweep_only_registers_it_once(_started_scheduler_guard, _stub_job_body):
    settings = Settings(
        environment="test",
        database_url="sqlite:///:memory:",
        audit_retention_job_enabled=True,
        session_idle_sweep_enabled=True,
    )
    scheduler_module.start_scheduler(settings)  # must not raise

    job_ids = [j.id for j in scheduler_module._scheduler.get_jobs()]
    assert job_ids.count(scheduler_module.IDLE_SESSION_JOB_ID) == 1


def test_start_scheduler_called_twice_does_not_duplicate_the_job(_started_scheduler_guard, _stub_job_body):
    settings = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_sync_scheduler_enabled=True, bamboo_sync_interval_hours=6.0,
    )
    scheduler_module.start_scheduler(settings)
    scheduler_module.start_scheduler(settings)  # simulates a reload hitting this again

    job_ids = [j.id for j in scheduler_module._scheduler.get_jobs()]
    assert job_ids.count(scheduler_module.JOB_ID) == 1


def test_shutdown_scheduler_stops_and_clears_the_singleton(_started_scheduler_guard, _stub_job_body):
    settings = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_sync_scheduler_enabled=True, bamboo_sync_interval_hours=6.0,
    )
    scheduler_module.start_scheduler(settings)
    assert scheduler_module._scheduler is not None

    scheduler_module.shutdown_scheduler()
    assert scheduler_module._scheduler is None


def test_shutdown_scheduler_is_safe_when_never_started(_started_scheduler_guard):
    scheduler_module.shutdown_scheduler()  # must not raise


# --- v2.28.0 (CP-01): environment-specific fixed-clock schedule ---
def _fields(trigger):
    return {f.name: str(f) for f in trigger.fields}


def test_sync_trigger_defaults_to_existing_six_hourly_slots():
    trigger, hour, minute = scheduler_module.build_bamboo_sync_trigger(
        Settings(environment="test", database_url="sqlite:///:memory:")
    )
    assert (hour, minute) == ("0,6,12,18", "0")
    assert _fields(trigger)["hour"] == "0,6,12,18" and _fields(trigger)["minute"] == "0"
    assert str(trigger.timezone) == "UTC"


def test_sync_trigger_production_every_thirty_minutes():
    from datetime import UTC, datetime

    trigger, hour, minute = scheduler_module.build_bamboo_sync_trigger(
        Settings(environment="test", database_url="sqlite:///:memory:",
                 bamboo_sync_cron_hour="*", bamboo_sync_cron_minute="0,30")
    )
    assert (hour, minute) == ("*", "0,30")
    now = datetime(2026, 12, 10, 13, 7, 41, tzinfo=UTC)
    assert trigger.get_next_fire_time(None, now) == datetime(2026, 12, 10, 13, 30, tzinfo=UTC)
    # A restart exactly between slots never fires immediately.
    assert trigger.get_next_fire_time(None, now) > now


def test_invalid_sync_schedule_falls_back_with_a_warning(caplog):
    import logging

    with caplog.at_level(logging.WARNING, logger="app.services.scheduler"):
        trigger, hour, minute = scheduler_module.build_bamboo_sync_trigger(
            Settings(environment="test", database_url="sqlite:///:memory:",
                     bamboo_sync_cron_hour="25", bamboo_sync_cron_minute="every-half-hour")
        )
    assert (hour, minute) == ("0,6,12,18", "0")
    assert _fields(trigger)["hour"] == "0,6,12,18"
    assert "Invalid BambooHR sync schedule" in caplog.text
