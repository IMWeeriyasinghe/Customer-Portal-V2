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
from datetime import UTC, datetime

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
    db: Session, *, actor_user_id: uuid.UUID
) -> ViewAsSession | None:
    """
    App-level concurrency safety net for start_view_as (mgmt-ux-viewas,
    2026-10). This codebase deliberately does not use a filtered/partial
    unique index to enforce "one active session per actor" at the
    database level - see the team_member_exclusions migration docstring
    for the cross-dialect (SQLite vs Azure SQL filtered index) portability
    concern that convention is working around. start_view_as's own
    check-then-insert is therefore not fully atomic: two concurrent
    requests for the same admin could both pass the "no existing active
    session" check before either INSERT commits.

    Call this immediately after committing a new ViewAsSession row. If
    more than one `ended_at IS NULL` row now exists for the actor, the
    earliest-started row wins (ties broken by id) and every other row -
    including possibly the one the caller just created - is immediately
    closed with ended_reason="superseded" and an audited
    `view_as.superseded` event naming the winning session.

    Returns the winning session (never None when the caller's own,
    just-committed session is passed through intact), or None only if,
    implausibly, no active row exists at all (defensive - should not
    happen given the caller just created one).
    """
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

    now = datetime.now(UTC)
    for loser in active_rows[1:]:
        loser.ended_at = now
        loser.ended_reason = "superseded"
        db.commit()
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
