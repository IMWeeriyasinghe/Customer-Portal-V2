"""
app/services/sync/lock.py - the mutual-exclusion lock that keeps the
scheduled 6-hourly BambooHR sync and a manual "Run sync now" (or two
concurrent manual triggers) from ever running at the same time.
"""
from datetime import UTC, datetime, timedelta

from app.models.sync import SyncLock
from app.services.sync.lock import LOCK_ID, release_sync_lock, try_acquire_sync_lock


def test_first_acquire_succeeds_on_a_fresh_database(db_session):
    """The seed row doesn't exist yet (Base.metadata.create_all() doesn't run migration data) - must self-heal."""
    assert try_acquire_sync_lock(db_session, holder="test-a") is True
    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_at is not None
    assert lock.locked_by == "test-a"


def test_second_acquire_fails_while_held(db_session):
    assert try_acquire_sync_lock(db_session, holder="first") is True
    assert try_acquire_sync_lock(db_session, holder="second") is False

    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_by == "first"  # the second attempt never touched it


def test_release_then_reacquire_succeeds(db_session):
    assert try_acquire_sync_lock(db_session, holder="first") is True
    release_sync_lock(db_session)
    assert try_acquire_sync_lock(db_session, holder="second") is True

    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_by == "second"


def test_stale_lock_is_reclaimable(db_session):
    """
    A process that crashed/was killed after acquiring the lock but before
    reaching its `finally` release must not wedge the sync forever - a
    lock held past the staleness window is treated as abandoned.
    """
    db_session.add(
        SyncLock(id=LOCK_ID, locked_by="crashed-process", locked_at=datetime.now(UTC) - timedelta(hours=2))
    )
    db_session.commit()

    assert try_acquire_sync_lock(db_session, holder="recovery") is True
    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_by == "recovery"


def test_recently_locked_is_not_stale(db_session):
    db_session.add(SyncLock(id=LOCK_ID, locked_by="recent", locked_at=datetime.now(UTC) - timedelta(minutes=1)))
    db_session.commit()

    assert try_acquire_sync_lock(db_session, holder="other") is False


def test_release_is_safe_even_if_never_held(db_session):
    """A finally-block release must never raise, even on a path that never actually acquired the lock."""
    release_sync_lock(db_session)  # must not raise
