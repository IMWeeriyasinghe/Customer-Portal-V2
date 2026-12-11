"""
v2.28.0 (CP-01) lock verification beyond the single-session tests in
test_sync_lock.py / test_sync_lock_fencing.py:

* real concurrency - separate connections and threads on one file-backed
  SQLite database (each worker its own Session, as in production);
* the Azure SQL code path of the orchestrator's fence (intermediate checks on
  a separate, immediately-committed heartbeat session; the final check inside
  the sync transaction). SQLite cannot run that path for real - a second
  writer waits on the sync transaction's write lock - so it is exercised with
  the dialect name forced to "mssql" and the heartbeat observed. This proves
  the routing and the rollback behaviour, NOT SQL Server's locking itself;
  that needs an authorised run against a deployed Azure SQL database.
"""
import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session, sessionmaker

import app.services.sync.orchestrator as orchestrator
from app import models  # noqa: F401  (registers all models on Base.metadata)
from app.core.db import Base
from app.models.client import Client
from app.models.sync import SyncLock, SyncRun
from app.services.sync.lock import (
    LOCK_ID,
    heartbeat_sync_lock,
    release_sync_lock,
    try_acquire_sync_lock,
)
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync


@pytest.fixture()
def file_engine(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'lock.db'}", connect_args={"check_same_thread": False, "timeout": 30}
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _input():
    return SyncInput(client_rows=[{"name": "Fenced Co", "source_key": "fenced-co"}])


def _age_lock(engine, minutes: int) -> None:
    with Session(engine) as s:
        s.execute(update(SyncLock).where(SyncLock.id == LOCK_ID)
                  .values(locked_at=datetime.now(UTC) - timedelta(minutes=minutes)))
        s.commit()


def test_concurrent_acquire_from_many_workers_has_exactly_one_winner(file_engine):
    with Session(file_engine) as s:  # seed the row so every thread races the same UPDATE
        s.add(SyncLock(id=LOCK_ID, locked_at=None, locked_by=""))
        s.commit()

    barrier = threading.Barrier(8)
    tokens: list[str | None] = []
    guard = threading.Lock()

    def worker(i: int) -> None:
        with Session(file_engine) as s:
            barrier.wait()
            token = try_acquire_sync_lock(s, holder=f"scheduled:{i}")
            with guard:
                tokens.append(token)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    winners = [t for t in tokens if t]
    assert len(tokens) == 8 and len(winners) == 1
    with Session(file_engine) as s:
        assert s.get(SyncLock, LOCK_ID).locked_by == winners[0]


def test_stale_reclaim_on_a_separate_connection_and_the_old_worker_is_fenced_out(file_engine):
    a = Session(file_engine)
    token_a = try_acquire_sync_lock(a, holder="scheduled:a")
    assert token_a
    _age_lock(file_engine, 61)

    with Session(file_engine) as b:
        token_b = try_acquire_sync_lock(b, holder="scheduled:b")
        assert token_b  # stale after 60 min: reclaimed

    # The expired worker A can neither refresh, release, nor commit a run.
    assert heartbeat_sync_lock(a, token=token_a) is False
    assert release_sync_lock(a, token=token_a) is False
    result = run_full_sync(a, _input(), mode=MODE_LIVE, lock_token=token_a)
    assert result.status == "FAILED" and result.sanitized_error.startswith("lock_lost")
    a.close()

    with Session(file_engine) as check:
        assert check.query(Client).count() == 0  # A's writes rolled back
        assert check.get(SyncLock, LOCK_ID).locked_by == token_b  # B untouched
        assert check.query(SyncRun).filter_by(status="SUCCESS").count() == 0


def test_lock_held_but_not_stale_cannot_be_reclaimed_by_a_peer(file_engine):
    with Session(file_engine) as a:
        token_a = try_acquire_sync_lock(a, holder="scheduled:a")
    _age_lock(file_engine, 59)
    with Session(file_engine) as b:
        assert try_acquire_sync_lock(b, holder="scheduled:b") is None
    with Session(file_engine) as a:
        assert heartbeat_sync_lock(a, token=token_a) is True


def test_owner_run_on_its_own_connection_commits_and_leaves_lock_held(file_engine):
    with Session(file_engine) as a:
        token = try_acquire_sync_lock(a, holder="scheduled:a")
        assert run_full_sync(a, _input(), mode=MODE_LIVE, lock_token=token).status == "SUCCESS"
    with Session(file_engine) as check:
        assert check.query(Client).count() == 1
        assert check.get(SyncLock, LOCK_ID).locked_by == token  # released only by the caller
        assert release_sync_lock(check, token=token)


# --- Azure SQL routing of the fence -------------------------------------------------------------

@pytest.fixture()
def mssql_routed(db_session, monkeypatch):
    """Force the orchestrator onto its non-SQLite branch and record every
    intermediate heartbeat (which session it ran on, and its answer)."""
    monkeypatch.setattr(db_session.get_bind().dialect, "name", "mssql")
    calls: list[tuple[Session, str]] = []
    answers: list[bool] = []

    def spy(session, *, token, lock_id=LOCK_ID):
        calls.append((session, token))
        return answers.pop(0) if answers else True

    monkeypatch.setattr(orchestrator, "heartbeat_sync_lock", spy)
    return calls, answers


def test_azure_path_intermediate_fences_use_a_separate_session(db_session, mssql_routed):
    calls, _ = mssql_routed
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")

    result = run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token)

    assert result.status == "SUCCESS"
    assert len(calls) >= 3  # every stage boundary before the commit
    assert all(session is not db_session for session, _ in calls)
    assert all(t == token for _, t in calls)


def test_azure_path_final_fence_runs_in_the_sync_transaction(db_session, mssql_routed, monkeypatch):
    """Intermediate heartbeats all say "owned", but ownership is lost just
    before commit: the in-transaction final fence must catch it."""
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")
    real_stage = orchestrator.sync_leave_requests_stage

    def stage_then_lose(db, rows):
        out = real_stage(db, rows)
        db.execute(update(SyncLock).where(SyncLock.id == LOCK_ID).values(locked_by="scheduled:2:x"))
        return out

    monkeypatch.setattr(orchestrator, "sync_leave_requests_stage", stage_then_lose)
    result = run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token)

    assert result.status == "FAILED"
    assert "lock_lost" in result.sanitized_error and "commit" in result.sanitized_error
    assert db_session.query(Client).count() == 0


def test_azure_path_lost_heartbeat_mid_run_rolls_back_and_records_failure(db_session, mssql_routed):
    _, answers = mssql_routed
    answers.extend([True, False])  # owned at the first stage, lost at the second
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")

    result = run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token)

    assert result.status == "FAILED" and result.sanitized_error.startswith("lock_lost")
    assert db_session.query(Client).count() == 0
    assert db_session.query(SyncRun).one().status == "FAILED"


def test_sqlite_path_never_opens_a_side_session(db_session, monkeypatch):
    calls: list[object] = []
    monkeypatch.setattr(orchestrator, "heartbeat_sync_lock", lambda *a, **k: calls.append(a) or True)
    token = try_acquire_sync_lock(db_session, holder="scheduled:1")
    assert run_full_sync(db_session, _input(), mode=MODE_LIVE, lock_token=token).status == "SUCCESS"
    assert calls == []


def test_sessionmaker_side_session_shares_the_engine_not_the_transaction(file_engine):
    """The side-session heartbeat commits on its own: its refresh is visible
    to a third connection while the caller's transaction is still open."""
    maker = sessionmaker(bind=file_engine)
    with maker() as owner:
        token = try_acquire_sync_lock(owner, holder="scheduled:1")
    _age_lock(file_engine, 30)
    with maker() as side:
        assert heartbeat_sync_lock(side, token=token)
    with maker() as observer:
        at = observer.get(SyncLock, LOCK_ID).locked_at
        at = at if at.tzinfo else at.replace(tzinfo=UTC)
        assert datetime.now(UTC) - at < timedelta(minutes=1)
