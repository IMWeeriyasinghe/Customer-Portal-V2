"""
Mutual-exclusion lock for the BambooHR sync (see app/models/sync.py's
SyncLock docstring for why this is its own table rather than reusing
sync_runs' own RUNNING status).

``sync_locks.id`` is an ordinary string primary key, not a true one-row
constraint - every function here takes an optional ``lock_id`` (defaulting
to the original BambooHR lock, so that call site's behaviour is completely
unchanged) so a second, independent named lock can share this same table
without a migration. The Entra directory sync (2.13.0) uses
``ENTRA_DIRECTORY_LOCK_ID`` this way - a manual "Refresh directory" click
and the scheduled sync tick can never run concurrently, exactly like the
BambooHR sync/its own manual trigger, via the identical mechanism.

Always call these with a dedicated, short-lived Session distinct from
whatever session runs the actual sync - acquire/release each do their own
immediate commit, independent of the sync's own (possibly long, possibly
rolled-back) transaction.

Ownership (v2.28.0, CP-01): every acquire writes a unique holder TOKEN into
``locked_by`` and returns it. ``release_sync_lock`` and
``heartbeat_sync_lock`` only act when the caller presents that token, so a
worker whose lock was reclaimed as stale can never release (or refresh) the
new holder's lock. ``fence_sync_lock`` is the in-transaction variant the
orchestrator runs on the SYNC session itself: an owner-checked UPDATE that
(a) aborts the run when ownership was lost and (b) takes a row lock on the
lock row inside the sync transaction, so a concurrent stale-reclaim attempt
serialises behind the sync's commit/rollback instead of overlapping it.
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.sync import SyncLock

LOCK_ID = "bamboo_sync"
ENTRA_DIRECTORY_LOCK_ID = "entra_directory_sync"
LOCK_ID_MERCH_HUBSPOT = "merchandise_hubspot_sync"

# Crash-recovery escape hatch: if a process holding the lock is killed
# without reaching its `finally` release, the lock would otherwise be held
# forever - a lock older than its threshold is treated as abandoned and
# reclaimable. Per lock id (v2.28.0): the BambooHR sync now runs every 30 min
# in Production, and its observed maximum run time (~21 min) is too close to
# the previous 30-minute threshold, so it is reclaimable only after 60 min
# (and is kept fresh by heartbeats while running). Every other lock keeps
# its existing 30-minute behaviour unchanged.
STALE_AFTER = timedelta(minutes=30)
STALE_AFTER_BY_LOCK_ID: dict[str, timedelta] = {LOCK_ID: timedelta(minutes=60)}

_TOKEN_MAX = 64  # sync_locks.locked_by is String(64)


def stale_after_for(lock_id: str) -> timedelta:
    return STALE_AFTER_BY_LOCK_ID.get(lock_id, STALE_AFTER)


def new_lock_token(holder: str) -> str:
    """A unique ownership token: ``<holder>:<random>``, within the column limit."""
    suffix = uuid.uuid4().hex[:16]
    return f"{holder[: _TOKEN_MAX - len(suffix) - 1]}:{suffix}"


def _try_update(db: Session, *, lock_id: str, now: datetime, stale_cutoff: datetime, token: str) -> bool:
    result = db.execute(
        update(SyncLock)
        .where(SyncLock.id == lock_id)
        .where(or_(SyncLock.locked_at.is_(None), SyncLock.locked_at < stale_cutoff))
        .values(locked_at=now, locked_by=token)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result.rowcount == 1


def try_acquire_sync_lock(db: Session, *, holder: str, lock_id: str = LOCK_ID) -> str | None:
    """
    Atomic compare-and-set: succeeds only if the lock is currently free
    (locked_at is NULL) or stale. Returns the new ownership TOKEN when THIS
    call acquired it (truthy - existing ``if not try_acquire_sync_lock(...)``
    call sites keep working), else None. Never blocks/waits.
    """
    now = datetime.now(UTC)
    stale_cutoff = now - stale_after_for(lock_id)
    token = new_lock_token(holder)
    if _try_update(db, lock_id=lock_id, now=now, stale_cutoff=stale_cutoff, token=token):
        return token

    # The UPDATE affected nothing - either genuinely locked, or this row
    # doesn't exist yet. The BambooHR lock row is always seeded by its own
    # migration's bulk_insert; a test database built with
    # Base.metadata.create_all() does not run that migration data, so
    # create it lazily here - same for a second named lock that has no
    # seed migration of its own at all. If another session/thread wins the
    # race to create it, its IntegrityError just means this call lost -
    # fall through to one retried compare-and-set either way.
    if db.get(SyncLock, lock_id) is None:
        db.add(SyncLock(id=lock_id, locked_at=None, locked_by=""))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        if _try_update(db, lock_id=lock_id, now=now, stale_cutoff=stale_cutoff, token=token):
            return token

    return None


def release_sync_lock(db: Session, *, lock_id: str = LOCK_ID, token: str | None = None) -> bool:
    """
    Releases the lock only when ``token`` matches the current holder - a
    worker whose lock was reclaimed can never clear its successor's lock.
    Returns whether a release happened. Safe to call when not holding it.

    ``token=None`` is the legacy unconditional release, kept only for
    backward compatibility; every in-repo caller passes its token.
    """
    stmt = update(SyncLock).where(SyncLock.id == lock_id)
    if token is not None:
        stmt = stmt.where(SyncLock.locked_by == token)
    result = db.execute(stmt.values(locked_at=None, locked_by="")
        .execution_options(synchronize_session=False))
    db.commit()
    return result.rowcount == 1


def heartbeat_sync_lock(db: Session, *, token: str, lock_id: str = LOCK_ID) -> bool:
    """Owner-checked refresh of locked_at on its own committed transaction.
    False = ownership lost (reclaimed or released) - the caller must stop."""
    result = db.execute(
        update(SyncLock)
        .where(SyncLock.id == lock_id, SyncLock.locked_by == token)
        .values(locked_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result.rowcount == 1


def fence_sync_lock(db: Session, *, token: str, lock_id: str = LOCK_ID) -> bool:
    """
    In-transaction ownership check for the session that carries the sync's
    own writes. Executes the owner-checked UPDATE WITHOUT committing, so:

    * rowcount 0 -> ownership was lost: the caller must roll back.
    * rowcount 1 -> the lock row is now write-locked by this transaction
      (SQL Server row X-lock / SQLite reserved write lock) until it commits
      or rolls back; a concurrent stale-reclaim UPDATE blocks behind it and,
      once this commit lands, re-evaluates against the refreshed locked_at
      and fails. The sync's data and its ownership proof therefore commit
      atomically - a stale worker can never commit after losing ownership.
    """
    result = db.execute(
        update(SyncLock)
        .where(SyncLock.id == lock_id, SyncLock.locked_by == token)
        .values(locked_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1
