"""
app/services/sync/lock.py - the mutual-exclusion lock that keeps the
scheduled (fixed-clock, per-environment) BambooHR sync and a manual "Run sync now" (or two
concurrent manual triggers) from ever running at the same time.
"""
from datetime import UTC, datetime, timedelta

from app.models.sync import SyncLock
from app.services.sync.lock import LOCK_ID, release_sync_lock, try_acquire_sync_lock


def test_first_acquire_succeeds_on_a_fresh_database(db_session):
    """The seed row doesn't exist yet (Base.metadata.create_all() doesn't run migration data) - must self-heal."""
    assert try_acquire_sync_lock(db_session, holder="test-a")
    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_at is not None
    assert lock.locked_by.startswith("test-a:")


def test_second_acquire_fails_while_held(db_session):
    assert try_acquire_sync_lock(db_session, holder="first")
    assert not try_acquire_sync_lock(db_session, holder="second")

    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_by.startswith("first:")  # the second attempt never touched it


def test_release_then_reacquire_succeeds(db_session):
    assert try_acquire_sync_lock(db_session, holder="first")
    release_sync_lock(db_session)
    assert try_acquire_sync_lock(db_session, holder="second")

    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_by.startswith("second:")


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

    assert try_acquire_sync_lock(db_session, holder="recovery")
    lock = db_session.get(SyncLock, LOCK_ID)
    assert lock.locked_by.startswith("recovery:")


def test_recently_locked_is_not_stale(db_session):
    db_session.add(SyncLock(id=LOCK_ID, locked_by="recent", locked_at=datetime.now(UTC) - timedelta(minutes=1)))
    db_session.commit()

    assert not try_acquire_sync_lock(db_session, holder="other")


def test_release_is_safe_even_if_never_held(db_session):
    """A finally-block release must never raise, even on a path that never actually acquired the lock."""
    release_sync_lock(db_session)  # must not raise


# --- v2.28.0 (CP-01): ownership tokens, owner-checked release/heartbeat, fencing ---
from app.services.sync.lock import (  # noqa: E402
    ENTRA_DIRECTORY_LOCK_ID,
    LOCK_ID_MERCH_HUBSPOT,
    fence_sync_lock,
    heartbeat_sync_lock,
    stale_after_for,
)


def test_acquire_returns_unique_tokens_each_time(db_session):
    first = try_acquire_sync_lock(db_session, holder="h")
    release_sync_lock(db_session, token=first)
    second = try_acquire_sync_lock(db_session, holder="h")
    assert first and second and first != second
    assert len(second) <= 64


def test_non_holder_cannot_release(db_session):
    token = try_acquire_sync_lock(db_session, holder="owner")
    assert release_sync_lock(db_session, token="someone-else:123") is False
    assert db_session.get(SyncLock, LOCK_ID).locked_by == token
    assert not try_acquire_sync_lock(db_session, holder="intruder")
    assert release_sync_lock(db_session, token=token) is True
    assert db_session.get(SyncLock, LOCK_ID).locked_at is None


def test_heartbeat_by_owner_refreshes_and_by_non_holder_fails(db_session):
    token = try_acquire_sync_lock(db_session, holder="owner")
    lock = db_session.get(SyncLock, LOCK_ID)
    lock.locked_at = datetime.now(UTC) - timedelta(minutes=50)
    db_session.commit()
    assert heartbeat_sync_lock(db_session, token="not-the-owner") is False
    assert heartbeat_sync_lock(db_session, token=token) is True
    db_session.refresh(lock)
    locked_at = lock.locked_at if lock.locked_at.tzinfo else lock.locked_at.replace(tzinfo=UTC)
    assert datetime.now(UTC) - locked_at < timedelta(minutes=1)


def test_reclaimed_worker_cannot_release_successor_lock(db_session):
    """The exact defect: A goes stale, B reclaims, A finishes and releases -> B must keep it."""
    a = try_acquire_sync_lock(db_session, holder="A")
    lock = db_session.get(SyncLock, LOCK_ID)
    lock.locked_at = datetime.now(UTC) - timedelta(minutes=61)
    db_session.commit()
    b = try_acquire_sync_lock(db_session, holder="B")
    assert b
    assert release_sync_lock(db_session, token=a) is False
    assert heartbeat_sync_lock(db_session, token=a) is False
    assert fence_sync_lock(db_session, token=a) is False
    db_session.rollback()
    assert db_session.get(SyncLock, LOCK_ID).locked_by == b
    assert not try_acquire_sync_lock(db_session, holder="C")


def test_bamboo_lock_is_stale_only_after_sixty_minutes(db_session):
    db_session.add(SyncLock(id=LOCK_ID, locked_by="slow", locked_at=datetime.now(UTC) - timedelta(minutes=45)))
    db_session.commit()
    assert not try_acquire_sync_lock(db_session, holder="x")
    assert stale_after_for(LOCK_ID) == timedelta(minutes=60)


def test_other_locks_keep_their_thirty_minute_threshold(db_session):
    assert stale_after_for(ENTRA_DIRECTORY_LOCK_ID) == timedelta(minutes=30)
    assert stale_after_for(LOCK_ID_MERCH_HUBSPOT) == timedelta(minutes=30)
    stale = datetime.now(UTC) - timedelta(minutes=31)
    db_session.add(SyncLock(id=LOCK_ID_MERCH_HUBSPOT, locked_by="old", locked_at=stale))
    db_session.commit()
    assert try_acquire_sync_lock(db_session, holder="hubspot", lock_id=LOCK_ID_MERCH_HUBSPOT)


def test_named_locks_are_independent(db_session):
    assert try_acquire_sync_lock(db_session, holder="bamboo")
    assert try_acquire_sync_lock(db_session, holder="entra", lock_id=ENTRA_DIRECTORY_LOCK_ID)
    assert try_acquire_sync_lock(db_session, holder="hubspot", lock_id=LOCK_ID_MERCH_HUBSPOT)
