"""
Mutual-exclusion lock for the BambooHR sync (see app/models/sync.py's
SyncLock docstring for why this is its own table rather than reusing
sync_runs' own RUNNING status).

Always call these with a dedicated, short-lived Session distinct from
whatever session runs the actual sync - acquire/release each do their own
immediate commit, independent of the sync's own (possibly long, possibly
rolled-back) transaction.
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.sync import SyncLock

LOCK_ID = "bamboo_sync"

# A real sync (even with the parallelized BambooHR fetch) is not expected
# to run anywhere near this long. This is purely a crash-recovery escape
# hatch: if a process holding the lock is killed/crashes without reaching
# the `finally` release, the lock would otherwise be held forever - a
# stale lock older than this is treated as abandoned and reclaimable.
STALE_AFTER = timedelta(minutes=30)


def _try_update(db: Session, *, now: datetime, stale_cutoff: datetime, holder: str) -> bool:
    result = db.execute(
        update(SyncLock)
        .where(SyncLock.id == LOCK_ID)
        .where(or_(SyncLock.locked_at.is_(None), SyncLock.locked_at < stale_cutoff))
        .values(locked_at=now, locked_by=holder)
    )
    db.commit()
    return result.rowcount == 1


def try_acquire_sync_lock(db: Session, *, holder: str) -> bool:
    """
    Atomic compare-and-set: succeeds only if the lock is currently free
    (locked_at is NULL) or stale. Returns whether THIS call acquired it -
    never blocks/waits, so callers decide immediately what to do if the
    lock is already held (reject a manual trigger, skip a scheduled tick).
    """
    now = datetime.now(UTC)
    stale_cutoff = now - STALE_AFTER
    if _try_update(db, now=now, stale_cutoff=stale_cutoff, holder=holder):
        return True

    # The UPDATE affected nothing - either genuinely locked, or the single
    # seed row doesn't exist yet. Production always has it (the migration
    # that creates sync_locks seeds it via bulk_insert); a test database
    # built with Base.metadata.create_all() does not run that migration
    # data, so create it lazily here. If another session/thread wins the
    # race to create it, its IntegrityError just means this call lost -
    # fall through to one retried compare-and-set either way.
    if db.get(SyncLock, LOCK_ID) is None:
        db.add(SyncLock(id=LOCK_ID, locked_at=None, locked_by=""))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        return _try_update(db, now=now, stale_cutoff=stale_cutoff, holder=holder)

    return False


def release_sync_lock(db: Session) -> None:
    """Always safe to call even if this process didn't actually hold the lock (e.g. a stale reclaim raced)."""
    db.execute(update(SyncLock).where(SyncLock.id == LOCK_ID).values(locked_at=None, locked_by=""))
    db.commit()
