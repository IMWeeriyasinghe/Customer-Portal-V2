"""
app/services/scheduler.py's run_scheduled_sync - the function APScheduler
calls every N hours. Tested by calling it directly (never actually
starting/waiting on a real scheduler) with app.services.scheduler's own
module-level SessionLocal/get_settings monkeypatched to point at an
isolated in-memory test database, exactly the way the real function is
wired to the app's real database in production.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.services.scheduler as scheduler_module
from app.core.config import Settings
from app.core.db import Base
from app.models.sync import SyncRun
from app.models.user import User
from app.services.sync.lock import try_acquire_sync_lock
from app.services.sync.orchestrator import SyncInput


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
    assert try_acquire_sync_lock(lock_db, holder="another-run") is True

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
