"""
v2.28.0 (CP-01): a sync run whose SyncLock ownership was lost must never
commit. The ownership proof (an owner-checked UPDATE of the lock row) runs
on the sync's own session/transaction immediately before commit, so the
data and the proof commit atomically or not at all.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

import app.services.sync.orchestrator as orchestrator
from app.models.client import Client
from app.models.sync import SyncLock, SyncRun
from app.services.sync.lock import LOCK_ID, release_sync_lock, try_acquire_sync_lock
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync


def _input():
    return SyncInput(client_rows=[{"name": "Fenced Co", "source_key": "fenced-co"}])


def test_owner_run_commits_and_refreshes_the_lock(db_session):
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")
    lock = db_session.get(SyncLock, LOCK_ID)
    lock.locked_at = datetime.now(UTC) - timedelta(minutes=40)
    db_session.commit()

    result = run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token)

    assert result.status == "SUCCESS"
    assert db_session.query(Client).filter_by(source_key="fenced-co").count() == 1
    db_session.refresh(lock)
    at = lock.locked_at if lock.locked_at.tzinfo else lock.locked_at.replace(tzinfo=UTC)
    assert datetime.now(UTC) - at < timedelta(minutes=1)  # fence refreshed it in the same commit
    assert release_sync_lock(db_session, token=token)


def test_run_whose_lock_was_reclaimed_before_start_writes_nothing(db_session):
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")
    db_session.execute(update(SyncLock).where(SyncLock.id == LOCK_ID).values(locked_by="manual:x:thief"))
    db_session.commit()

    result = run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token)

    assert result.status == "FAILED"
    assert result.sanitized_error.startswith("lock_lost")
    assert db_session.query(Client).count() == 0
    assert db_session.get(SyncLock, LOCK_ID).locked_by == "manual:x:thief"


def test_lock_lost_mid_run_rolls_back_every_write(db_session, monkeypatch):
    """Ownership taken over after earlier stages already flushed data: the
    final fence fails and the whole transaction (clients included) rolls back."""
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")
    real_stage = orchestrator.sync_leave_requests_stage

    def _stage_then_lose_lock(db, rows):
        out = real_stage(db, rows)
        db.execute(
            update(SyncLock).where(SyncLock.id == LOCK_ID).values(locked_by="scheduled:2:reclaimer")
        )
        return out

    monkeypatch.setattr(orchestrator, "sync_leave_requests_stage", _stage_then_lose_lock)

    result = run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token)

    assert result.status == "FAILED"
    assert "lock_lost" in result.sanitized_error and "commit" in result.sanitized_error
    assert db_session.query(Client).count() == 0
    failed = db_session.query(SyncRun).one()
    assert failed.status == "FAILED"


def test_without_token_behaviour_is_unchanged(db_session):
    result = run_full_sync(db_session, _input(), mode=MODE_LIVE)
    assert result.status == "SUCCESS"
    assert db_session.query(Client).count() == 1


def test_manual_and_scheduled_cannot_overlap(db_session):
    scheduled = try_acquire_sync_lock(db_session, holder="scheduled:1")
    assert scheduled
    assert not try_acquire_sync_lock(db_session, holder="manual:admin")
    assert release_sync_lock(db_session, token=scheduled)
    assert try_acquire_sync_lock(db_session, holder="manual:admin")
