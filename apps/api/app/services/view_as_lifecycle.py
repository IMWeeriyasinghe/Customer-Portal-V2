"""
Shared View-As session expiry logic (2.3.2).

Extracted from app/api/deps.py's original per-request lazy-expire so the
same closing + audit behavior can be reused from three call sites:

* app/api/deps.py::_active_view_as_session - per-actor, only reachable when
  a request presents a matching X-View-As-Session key (never fires for a
  session whose raw key is gone - closed tab, cleared storage, different
  device).
* app/api/v1/admin.py::start_view_as - per-actor, runs BEFORE the "already
  active" block so an expired-but-unended row can never wrongly block a
  new session (the bug this module fixes).
* app/services/scheduler.py's scheduled sweep - unscoped (all actors),
  proactively closes rows nobody ever revisits.

Idempotent: a row is only ever matched while `ended_at IS NULL`, so running
this twice in a row closes nothing the second time.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import and_, exists, literal, select
from sqlalchemy.orm import Session

from app.models.view_as import ViewAsSession
from app.services.audit import record_audit_event


def close_expired_view_as_sessions(
    db: Session, *, actor_user_id: uuid.UUID | None = None
) -> list[ViewAsSession]:
    """
    Closes every ViewAsSession row with `ended_at IS NULL` whose
    `expires_at` has passed, optionally scoped to one actor. Each closure
    is audited as `view_as.expired` - same action name and detail shape
    the original per-request lazy-expire already used, generalized to
    also cover PROSPECTIVE sessions (target_user_id is None there; the
    prospective email is used as target_id instead - the original
    per-request path never actually needed this because a prospective
    session with an expired key can't be reached via that path, but the
    admin-blocking check and the scheduled sweep both can hit one).

    Never touches a still-active (unexpired) row. Returns the rows closed,
    for callers that want a count/list (the sweep logs it; start_view_as
    doesn't need it beyond "did closing free up a slot").
    """
    query = db.query(ViewAsSession).filter(ViewAsSession.ended_at.is_(None))
    if actor_user_id is not None:
        query = query.filter(ViewAsSession.actor_user_id == actor_user_id)

    now = datetime.now(UTC)
    closed: list[ViewAsSession] = []
    for session in query.all():
        expires_at = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=UTC)
        if expires_at > now:
            continue
        session.ended_at = now
        session.ended_reason = "expired"
        db.commit()
        target_id = (
            str(session.target_user_id)
            if session.target_user_id is not None
            else (session.prospective_email_normalized or "")
        )
        record_audit_event(
            db,
            actor_user_id=session.actor_user_id,
            action="view_as.expired",
            correlation_id=str(session.id),
            target_type="user" if session.target_user_id is not None else "prospective_identity",
            target_id=target_id,
        )
        closed.append(session)
    return closed


def reconcile_concurrent_view_as_sessions(
    db: Session,
    *,
    actor_user_id: uuid.UUID,
    _test_sync_hook: Callable[[], None] | None = None,
) -> ViewAsSession | None:
    """
    App-level concurrency safety net for start_view_as (mgmt-ux-viewas,
    2026-10). This codebase deliberately does not use a filtered/partial
    unique index to enforce "one active session per actor" at the
    database level - see the team_member_exclusions migration docstring
    for the cross-dialect (SQLite vs Azure SQL filtered index) portability
    concern that convention is working around. start_view_as's own
    check-then-insert is therefore not protected by a single atomic
    transaction: two concurrent requests for the same admin could both
    pass the "no existing active session" SELECT before either INSERT
    commits, and could then both run THIS function concurrently too (each
    request calls it once, independently, right after its own insert).

    Call this immediately after committing a new ViewAsSession row. If
    more than one `ended_at IS NULL` row now exists for the actor, the
    earliest-started row wins (ties broken by id) and every other row -
    including possibly the one the caller just created - is closed with
    ended_reason="superseded" and an audited `view_as.superseded` event
    naming the winning session.

    Deterministic convergence under true concurrency: because the winner
    is computed purely from already-committed (started_at, id) values,
    two concurrent calls that each observe the same two active rows will
    independently compute the IDENTICAL winner/loser - they never
    disagree about who loses. What they could otherwise both attempt is
    closing+auditing that same loser twice. That specific double-audit
    race is closed by using a conditional UPDATE (`WHERE id = ... AND
    ended_at IS NULL`) as a compare-and-swap: only the call whose UPDATE
    actually flips the row from active to ended (SQL-engine-serialized,
    so exactly one caller can ever win this for a given row) proceeds to
    write its audit event; the other sees `affected == 0` and skips both
    the write and the audit - see
    test_concurrent_reconcile_calls_produce_exactly_one_survivor_and_one_audit_event
    in tests/authorization/test_view_as.py, which forces this exact window
    open with a threading.Barrier and asserts on both the final DB state
    and the audit trail.

    Returns the winning session (never None when the caller's own,
    just-committed session is passed through intact), or None only if,
    implausibly, no active row exists at all (defensive - should not
    happen given the caller just created one).

    Calls `db.commit()` first (even though nothing may be pending) to
    guarantee the SELECT below reads the latest committed state rather
    than a transaction/read-snapshot this session may still be holding
    open from earlier queries in the same request - without this, an
    intermittent real-concurrency test run (~1 in 10) showed this
    function's own SELECT can miss a row another connection committed
    only moments earlier, wrongly concluding the caller's own session is
    the sole/winning one when it was actually not.
    """
    db.commit()
    active_rows = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == actor_user_id, ViewAsSession.ended_at.is_(None))
        .order_by(ViewAsSession.started_at.asc(), ViewAsSession.id.asc())
        .all()
    )
    if not active_rows:
        return None
    winner = active_rows[0]
    if len(active_rows) == 1:
        return winner

    if _test_sync_hook is not None:
        # Test-only synchronization seam - never passed in production
        # (default None; every real call site omits it). Lets a test force
        # two genuinely concurrent calls, each with their own independent
        # DB Session/thread, to both reach this exact point - both having
        # already read the identical two active rows via the SELECT above -
        # before either proceeds to the compare-and-swap UPDATE below. That
        # is the precise race window the UPDATE...WHERE guard exists to
        # close; see test_concurrent_reconcile_calls_produce_exactly_one_
        # survivor_and_one_audit_event in tests/authorization/test_view_as.py.
        _test_sync_hook()

    now = datetime.now(UTC)
    for loser in active_rows[1:]:
        # Compare-and-swap: the WHERE clause re-checks `ended_at IS NULL`
        # at UPDATE time (not just at the SELECT above), so only one of
        # two concurrent callers racing on the identical loser can ever
        # get affected == 1 for it - the DB engine serializes the two
        # UPDATEs, and the second necessarily sees the row already ended.
        affected = (
            db.query(ViewAsSession)
            .filter(ViewAsSession.id == loser.id, ViewAsSession.ended_at.is_(None))
            .update({"ended_at": now, "ended_reason": "superseded"}, synchronize_session=False)
        )
        db.commit()
        if not affected:
            # A concurrent reconcile call for the same race already closed
            # (and audited) this exact loser - do not audit it a second
            # time for the same closure.
            continue
        target_id = (
            str(loser.target_user_id)
            if loser.target_user_id is not None
            else (loser.prospective_email_normalized or "")
        )
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            action="view_as.superseded",
            correlation_id=str(loser.id),
            target_type="user" if loser.target_user_id is not None else "prospective_identity",
            target_id=target_id,
            details={
                "end_reason": "superseded",
                "cause": "concurrent_start_conflict",
                "winner_session_id": str(winner.id),
            },
        )
    return winner


def insert_view_as_session_if_none_active(db: Session, session: ViewAsSession) -> bool:
    """
    Atomically inserts `session` (not yet added to `db`) IF AND ONLY IF no
    other `ended_at IS NULL` row currently exists for `session.actor_user_id`
    - a single `INSERT ... SELECT ... WHERE NOT EXISTS (...)` statement, not
    a separate SELECT-then-INSERT from the ORM. This is the real fix for a
    bug `reconcile_concurrent_view_as_sessions` alone cannot close: that
    function re-decides the "winner" between two already-inserted rows
    using each row's `started_at` (captured client-side, in Python, BEFORE
    its own INSERT) - and a client-captured timestamp does not reliably
    correlate with the TRUE database commit order. Under genuine, near-
    simultaneous concurrent execution this allowed an intermittent (~1 in
    10 in a tight-loop stress test with no network latency) window where a
    session that had already been returned to its caller as the confirmed
    winner could be retroactively superseded by a sibling request whose
    row happened to carry an earlier timestamp despite committing later.

    This function closes that specific gap for its call site (creating the
    new session in start_view_as): by making "is there already an active
    session for this actor" and "insert mine" ONE atomic, database-
    engine-serialized statement, it becomes impossible for two concurrent
    callers to both succeed in inserting a new active row starting from a
    clean slate - the loser's INSERT affects zero rows and it can tell
    immediately via `rowcount`, before ever returning anything to its
    caller. (It does not by itself cover the override path's two-commit
    end-old-then-insert-new sequence, which is why
    reconcile_concurrent_view_as_sessions above remains in place as a
    defensive backstop for that narrower, compound scenario - a third
    concurrent non-override request landing in the brief window between
    the override's own "end old" and "insert new" commits.)

    `db.commit()` is called first for the same reason it is in
    reconcile_concurrent_view_as_sessions above - this statement must not
    run inside a transaction/read-view this session may still be holding
    open from earlier queries in the same request.

    Caller contract: `session` must have every column already set
    (including `created_at`/`updated_at`/`ended_reason`, which the ORM
    would normally default at flush time - that default never fires here
    since this bypasses a normal ORM-mediated insert). Returns True (and
    leaves `session` usable exactly as if `db.add(session); db.commit()`
    had succeeded) if the insert happened; False if it was skipped because
    an active session already existed - the caller must not treat
    `session` as persisted in that case.
    """
    db.commit()
    table = ViewAsSession.__table__
    now = datetime.now(UTC)
    if session.id is None:
        session.id = uuid.uuid4()
    if session.created_at is None:
        session.created_at = now
    if session.updated_at is None:
        session.updated_at = now
    if session.ended_reason is None:
        session.ended_reason = ""
    values = {
        "id": session.id,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "actor_user_id": session.actor_user_id,
        "target_user_id": session.target_user_id,
        "target_kind": session.target_kind,
        "prospective_email_normalized": session.prospective_email_normalized,
        "prospective_display_name": session.prospective_display_name,
        "reason": session.reason,
        "started_at": session.started_at,
        "ended_at": session.ended_at,
        "session_key_hash": session.session_key_hash,
        "expires_at": session.expires_at,
        "ended_reason": session.ended_reason,
    }
    cols = list(values.keys())
    guard = ~exists().where(
        and_(table.c.actor_user_id == session.actor_user_id, table.c.ended_at.is_(None))
    )
    select_stmt = select(*(literal(values[c]).label(c) for c in cols)).where(guard)
    result = db.execute(table.insert().from_select(cols, select_stmt))
    db.commit()
    return result.rowcount == 1
