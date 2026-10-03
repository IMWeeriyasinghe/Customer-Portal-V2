"""
UAT Round 3 §6 - real, server-enforced View-As. Proves the effective
scope actually changes (not merely that a ViewAsSession row exists), that
it is bound to the initiating session's key (not just actor_user_id), is
time-limited, refuses admin writes while active, and covers all 8
required test-role targets using the existing seeded relationships.
"""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.derived_access import (
    DERIVED_MANAGER_SCOPE,
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    SOURCE_CLIENT_DETAILS,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
)
from app.models.view_as import ViewAsSession

NOW = datetime(2026, 8, 28, tzinfo=UTC)


def _bp_grant(db, user, employee):
    db.add(
        DerivedAccessGrant(
            user_id=user.id, entra_object_id=user.entra_object_id or "", kind=KIND_BUSINESS_PARTNER,
            employee_id=employee.id, status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{user.id}:{employee.id}", first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db.commit()


def _cm_grant(db, user, client):
    db.add(
        DerivedAccessGrant(
            user_id=user.id, entra_object_id=user.entra_object_id or "", kind=KIND_CLIENT_MANAGER,
            client_id=client.id, manager_scope=DERIVED_MANAGER_SCOPE, status=GRANT_ACTIVE,
            source=SOURCE_CLIENT_DETAILS, source_key=f"derived:cm:{user.id}:{client.id}",
            first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db.commit()


@pytest.fixture
def derived_access_flags_on(monkeypatch):
    """Opt-in (not autouse) - only the new derived-View-As tests need the
    kill switches on; every other test in this file exercises direct
    relationships only."""
    from app.core.config import get_settings

    monkeypatch.setenv("DERIVED_ACCESS_READ_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _start_view_as(admin_client, target_user_id: str, reason: str = "UAT verification"):
    resp = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": target_user_id, "reason": reason}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_non_admin_cannot_start_view_as(client_factory, seeded):
    target = seeded["users"]["client_user_a"].id
    resp = client_factory("client_user_a").post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target), "reason": "trying anyway"}
    )
    assert resp.status_code == 403


def test_effective_scope_actually_changes_while_viewing_as(client_factory, seeded):
    """The concrete 'it's not a stub anymore' proof."""
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id

    session = _start_view_as(admin_client, str(target))
    key = session["session_key"]
    assert key

    admin_full = admin_client.get("/api/v1/staff").json()
    admin_names = {row["display_name"] for row in admin_full}
    assert "Amaya Wickrama" in admin_names  # admin sees everything, incl. Client C

    viewed = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": key}).json()
    viewed_names = {row["display_name"] for row in viewed}
    assert viewed_names == {"Nadia Silva", "Tharindu Perera"}  # exactly Client User A's real scope


def test_missing_or_wrong_key_resolves_as_admins_own_scope_not_targets(client_factory, seeded):
    """
    The explicit session-binding regression test: a request with the
    correct actor but a missing/garbage key must never see the target's
    scope - this is what stops View-As started in one tab/device from
    silently affecting the same admin's other concurrent sessions.
    """
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id
    _start_view_as(admin_client, str(target))

    no_header = admin_client.get("/api/v1/staff").json()
    assert "Amaya Wickrama" in {row["display_name"] for row in no_header}

    wrong_header = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": "not-the-real-key"}).json()
    assert "Amaya Wickrama" in {row["display_name"] for row in wrong_header}


def test_one_active_session_at_a_time(client_factory, seeded):
    admin_client = client_factory("admin")
    target_a = seeded["users"]["client_user_a"].id
    target_b = seeded["users"]["manager_wide_a"].id

    _start_view_as(admin_client, str(target_a))
    second = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target_b), "reason": "second attempt"}
    )
    assert second.status_code == 409


def test_expired_unended_session_does_not_block_a_new_one(client_factory, seeded):
    """2.3.2 regression: a session whose TTL passed without the admin ever
    clicking "Exit view" (raw key gone - closed tab, cleared storage,
    different device) must not count as "active" for the next Start
    view-as - this is the actual reported Production bug ("already active"
    with nothing visibly active in the UI)."""
    admin_client = client_factory("admin")
    target_a = seeded["users"]["client_user_a"].id
    target_b = seeded["users"]["manager_wide_a"].id

    first = _start_view_as(admin_client, str(target_a))
    db = seeded["db"]
    row = db.query(ViewAsSession).filter(ViewAsSession.id == uuid.UUID(first["id"])).one()
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    second = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target_b), "reason": "after expiry"}
    )
    assert second.status_code == 201, second.text

    db.refresh(row)
    assert row.ended_at is not None
    assert row.ended_reason == "expired"

    from app.models.audit import AuditEvent

    actions = {e.action for e in db.query(AuditEvent).filter(AuditEvent.correlation_id == str(row.id)).all()}
    assert "view_as.expired" in actions


def test_genuinely_active_session_still_blocks_and_is_audited(client_factory, seeded):
    admin_client = client_factory("admin")
    target_a = seeded["users"]["client_user_a"].id
    target_b = seeded["users"]["manager_wide_a"].id

    first = _start_view_as(admin_client, str(target_a))
    second = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target_b), "reason": "second attempt"}
    )
    assert second.status_code == 409

    from app.models.audit import AuditEvent

    actions = {
        e.action
        for e in seeded["db"].query(AuditEvent).filter(AuditEvent.correlation_id == first["id"]).all()
    }
    assert "view_as.blocked" in actions


def test_active_session_conflict_includes_safe_metadata(client_factory, seeded):
    """
    mgmt-ux-viewas (2026-10): the 409 body must give the admin enough to
    understand and act on the conflict - target display name/email,
    start/expiry, and an explicit belongs_to_current_admin flag - without
    ever leaking the session key/hash.
    """
    admin_client = client_factory("admin")
    target_a = seeded["users"]["client_user_a"].id
    target_b = seeded["users"]["manager_wide_a"].id

    _start_view_as(admin_client, str(target_a), reason="first")
    second = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target_b), "reason": "second attempt"}
    )
    assert second.status_code == 409
    body = second.json()["detail"]
    assert body["error_code"] == "view_as_session_active"
    # Message names the current admin's own session, never "another admin".
    assert "another" not in body["message"].lower()
    info = body["active_session"]
    assert info["target_display_name"] == seeded["users"]["client_user_a"].display_name
    assert info["target_email"] == seeded["users"]["client_user_a"].email
    assert info["belongs_to_current_admin"] is True
    assert "started_at" in info and "expires_at" in info
    assert "session_key" not in info
    assert "session_key_hash" not in info


def test_override_ends_existing_and_starts_new_session_in_one_request(client_factory, seeded):
    admin_client = client_factory("admin")
    target_a = seeded["users"]["client_user_a"].id
    target_b = seeded["users"]["manager_wide_a"].id

    first = _start_view_as(admin_client, str(target_a), reason="first")

    override = admin_client.post(
        "/api/v1/admin/view-as",
        json={
            "target_user_id": str(target_b),
            "reason": "switching targets",
            "override_active_session": True,
        },
    )
    assert override.status_code == 201, override.text
    new_session = override.json()
    assert new_session["target_user_id"] == str(target_b)
    assert new_session["session_key"]

    db = seeded["db"]
    old_row = db.query(ViewAsSession).filter(ViewAsSession.id == uuid.UUID(first["id"])).one()
    assert old_row.ended_at is not None
    assert old_row.ended_reason == "superseded"

    # Exactly one active row remains for this admin.
    active_rows = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == old_row.actor_user_id, ViewAsSession.ended_at.is_(None))
        .all()
    )
    assert len(active_rows) == 1
    assert str(active_rows[0].id) == new_session["id"]

    from app.models.audit import AuditEvent

    superseded_events = (
        db.query(AuditEvent)
        .filter(AuditEvent.correlation_id == first["id"], AuditEvent.action == "view_as.superseded")
        .all()
    )
    assert len(superseded_events) == 1

    start_events = (
        db.query(AuditEvent)
        .filter(AuditEvent.correlation_id == new_session["id"], AuditEvent.action == "view_as.start")
        .all()
    )
    assert len(start_events) == 1
    assert start_events[0].details.get("superseded_session_id") == first["id"]

    # The old session's key no longer resolves to the target's scope.
    old_key = first["session_key"]
    resp = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": old_key})
    names = {row["display_name"] for row in resp.json()}
    assert "Amaya Wickrama" in names  # back to the admin's own full scope, not Client User A's


def test_override_without_existing_session_behaves_like_a_normal_start(client_factory, seeded):
    admin_client = client_factory("admin")
    target_a = seeded["users"]["client_user_a"].id
    resp = admin_client.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(target_a), "reason": "first ever", "override_active_session": True},
    )
    assert resp.status_code == 201, resp.text


def test_override_cannot_be_used_to_end_a_different_administrators_session(client_factory, seeded):
    """
    There is no cross-actor path in this model: start_view_as's
    existing-session lookup (override or not) is always filtered on
    actor_user_id == the calling admin's own id. Simulate "another
    administrator's active session" directly at the DB level (reusing an
    unrelated seeded user id purely as a distinct actor_user_id - no
    separate admin fixture exists in this seed) and prove the calling
    admin's own override never ends it.
    """
    admin_client = client_factory("admin")
    other_actor_id = seeded["users"]["client_user_a"].id  # stand-in for "a different administrator"
    target_for_other = seeded["users"]["manager_wide_a"].id
    target_for_me = seeded["users"]["diji_cs_ab"].id if "diji_cs_ab" in seeded["users"] else None

    db = seeded["db"]
    now = datetime.now(UTC)
    from app.services.view_as_security import generate_session_key, hash_session_key

    other_admins_session = ViewAsSession(
        actor_user_id=other_actor_id,
        target_user_id=target_for_other,
        reason="another administrator's own session",
        started_at=now,
        expires_at=now + timedelta(minutes=30),
        session_key_hash=hash_session_key(generate_session_key()),
    )
    db.add(other_admins_session)
    db.commit()

    payload = {
        "target_user_id": str(target_for_me or target_for_other),
        "reason": "my own session",
        "override_active_session": True,
    }
    resp = admin_client.post("/api/v1/admin/view-as", json=payload)
    assert resp.status_code == 201, resp.text

    db.refresh(other_admins_session)
    assert other_admins_session.ended_at is None
    assert other_admins_session.ended_reason == ""


def test_concurrent_start_reconciliation_keeps_earliest_and_closes_the_rest(seeded):
    """
    Direct-at-the-service-level simulation of the race start_view_as's
    check-then-insert cannot fully close on its own (see
    reconcile_concurrent_view_as_sessions's docstring): two rows for the
    same actor both end up active (as if two concurrent requests both
    passed the "no existing session" check before either committed), and
    reconciliation must leave exactly one survivor - the earliest-started.
    """
    from app.services.view_as_lifecycle import reconcile_concurrent_view_as_sessions
    from app.services.view_as_security import generate_session_key, hash_session_key

    db = seeded["db"]
    admin = seeded["users"]["admin"]
    target_a = seeded["users"]["client_user_a"]
    target_b = seeded["users"]["manager_wide_a"]
    now = datetime.now(UTC)

    older = ViewAsSession(
        actor_user_id=admin.id, target_user_id=target_a.id, reason="first",
        started_at=now, expires_at=now + timedelta(minutes=30),
        session_key_hash=hash_session_key(generate_session_key()),
    )
    newer = ViewAsSession(
        actor_user_id=admin.id, target_user_id=target_b.id, reason="second",
        started_at=now + timedelta(seconds=1), expires_at=now + timedelta(minutes=30),
        session_key_hash=hash_session_key(generate_session_key()),
    )
    db.add_all([older, newer])
    db.commit()

    winner = reconcile_concurrent_view_as_sessions(db, actor_user_id=admin.id)
    assert winner is not None
    assert winner.id == older.id

    db.refresh(older)
    db.refresh(newer)
    assert older.ended_at is None
    assert newer.ended_at is not None
    assert newer.ended_reason == "superseded"

    from app.models.audit import AuditEvent

    superseded = (
        db.query(AuditEvent)
        .filter(AuditEvent.correlation_id == str(newer.id), AuditEvent.action == "view_as.superseded")
        .all()
    )
    assert len(superseded) == 1


def _build_isolated_concurrency_db():
    """
    A real, file-backed SQLite database dedicated to the two genuine-
    concurrency tests below - deliberately NOT `seeded["db"]`'s own
    engine. `seeded` (conftest.py) uses `StaticPool`, which hands out the
    SAME single underlying sqlite3 connection object to every Session -
    fine for this suite's normal sequential tests, but genuinely unsafe
    for two Python threads to execute statements on at the same time: an
    early draft of the test below shared that connection across threads
    and hit a raw `IndexError: tuple index out of range` from the sqlite3
    driver itself under real concurrent cursor use - a DBAPI-level
    corruption artifact of two threads issuing statements on one shared
    connection, not a bug in this PR's application logic. A normal file-
    based SQLite database, in contrast, hands each Session its own real
    pooled connection (SQLAlchemy's default pool for a file URL), which is
    what two concurrent requests actually get against Azure SQL/a real
    SQLite file in production - so this is the faithful way to exercise
    the race, not a workaround that avoids it.

    Seeds the minimal rows the route logic under test actually touches:
    one Portal Admin (unrestricted operator_scope) and two ordinary
    Client Users, each with one ACTIVE client relationship (so
    `_assert_provisioned_target_eligible`'s effective-scope check passes -
    see admin.py::start_view_as).
    """
    import os
    import tempfile

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.db import Base
    from app.models.assignment import CLIENT_USER, STATUS_ACTIVE, UserClientAssignment
    from app.models.client import Client
    from app.models.user import User

    db_path = tempfile.mktemp(suffix=".sqlite3")
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    setup_db = SessionLocal()
    client = Client(name="Race Co", name_normalized="raceco", source_key="race")
    admin = User(entra_object_id="race-admin-oid", email="race.admin@example.com",
                 email_normalized="race.admin@example.com", is_portal_admin=True)
    target_a = User(entra_object_id="race-a-oid", email="race.a@example.com",
                     email_normalized="race.a@example.com")
    target_b = User(entra_object_id="race-b-oid", email="race.b@example.com",
                     email_normalized="race.b@example.com")
    setup_db.add_all([client, admin, target_a, target_b])
    setup_db.flush()
    setup_db.add_all([
        UserClientAssignment(
            user_id=target_a.id, client_id=client.id, assignment_type=CLIENT_USER, status=STATUS_ACTIVE
        ),
        UserClientAssignment(
            user_id=target_b.id, client_id=client.id, assignment_type=CLIENT_USER, status=STATUS_ACTIVE
        ),
    ])
    setup_db.commit()
    ids = {"admin": admin.id, "target_a": target_a.id, "target_b": target_b.id}
    setup_db.close()

    def cleanup():
        engine.dispose()
        if os.path.exists(db_path):
            os.remove(db_path)

    return engine, SessionLocal, ids, cleanup


def test_concurrent_reconcile_calls_produce_exactly_one_survivor_and_one_audit_event():
    """
    Real-concurrency proof, not a sequential restatement with a different
    name (per explicit review request). Two independent SQLAlchemy
    Sessions - each with its OWN real pooled connection to the same file-
    backed SQLite database (see _build_isolated_concurrency_db - never
    `seeded["db"]`'s shared-single-connection StaticPool engine, which is
    unsafe for genuine multi-threaded concurrent use) - each run
    `reconcile_concurrent_view_as_sessions` in its own real OS thread. A
    `threading.Barrier(2)` is wired through the function's
    `_test_sync_hook` test seam (view_as_lifecycle.py) so both threads are
    FORCED to have already executed their own SELECT of the active rows
    - both seeing the identical pre-close snapshot - before either is
    allowed to proceed to the loser-closing compare-and-swap UPDATE. This
    is deliberately NOT left to chance/incidental thread interleaving:
    without the barrier, Python's GIL + a single in-process SQLite
    connection make it likely but not guaranteed that one thread finishes
    entirely before the other starts, which would never actually exercise
    the race. The barrier makes the dangerous window happen on every run.

    Why this is a valid proof of the production code path: this is the
    exact function start_view_as calls after every insert (see
    admin.py::start_view_as's call to reconcile_concurrent_view_as_sessions
    immediately after creating a session) - not a reimplementation. The
    assertions below are the two properties a naive (non-CAS) "read, then
    unconditionally write" implementation would violate: closing the same
    loser twice, and auditing it twice.
    """
    import threading

    from app.models.audit import AuditEvent
    from app.services.view_as_lifecycle import reconcile_concurrent_view_as_sessions
    from app.services.view_as_security import generate_session_key, hash_session_key

    _engine, SessionLocal, ids, cleanup = _build_isolated_concurrency_db()
    db = SessionLocal()
    admin_id, target_a_id, target_b_id = ids["admin"], ids["target_a"], ids["target_b"]
    now = datetime.now(UTC)

    # The precondition this function exists to clean up: two active rows
    # for the same actor, as if two concurrent start_view_as calls had
    # both already passed the "no existing session" check and both
    # committed their own INSERT before either ran this reconciliation
    # step.
    older = ViewAsSession(
        actor_user_id=admin_id, target_user_id=target_a_id, reason="race-first",
        started_at=now, expires_at=now + timedelta(minutes=30),
        session_key_hash=hash_session_key(generate_session_key()),
    )
    newer = ViewAsSession(
        actor_user_id=admin_id, target_user_id=target_b_id, reason="race-second",
        started_at=now + timedelta(seconds=1), expires_at=now + timedelta(minutes=30),
        session_key_hash=hash_session_key(generate_session_key()),
    )
    db.add_all([older, newer])
    db.commit()
    older_id, newer_id = older.id, newer.id
    db.close()

    barrier = threading.Barrier(2)
    outcomes: dict[str, object] = {}
    errors: list[BaseException] = []

    def run(name: str, thread_db):
        try:
            result = reconcile_concurrent_view_as_sessions(
                thread_db, actor_user_id=admin_id, _test_sync_hook=barrier.wait
            )
            outcomes[name] = result.id if result is not None else None
        except BaseException as exc:  # noqa: BLE001 - surfaced via `errors` below
            errors.append(exc)
        finally:
            thread_db.close()

    db_1, db_2 = SessionLocal(), SessionLocal()
    t1 = threading.Thread(target=run, args=("t1", db_1))
    t2 = threading.Thread(target=run, args=("t2", db_2))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert not errors, f"reconcile raised under real concurrency: {errors}"
    assert not t1.is_alive() and not t2.is_alive(), "a thread deadlocked/hung on the barrier or the DB lock"

    # Both threads must agree on the SAME winner (older) - deterministic
    # convergence, not a coin flip.
    assert outcomes == {"t1": older_id, "t2": older_id}

    # Final DB state, read fresh (a third session, so no stale identity-map
    # values from either racing thread's own session leak into the
    # assertion): exactly one active row, and it is the correct one.
    verify_db = SessionLocal()
    active = (
        verify_db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == admin_id, ViewAsSession.ended_at.is_(None))
        .all()
    )
    assert [row.id for row in active] == [older_id]

    ended_newer = verify_db.query(ViewAsSession).filter(ViewAsSession.id == newer_id).one()
    assert ended_newer.ended_at is not None
    assert ended_newer.ended_reason == "superseded"

    # The property a naive (non-compare-and-swap) implementation would
    # violate under this exact forced race: exactly ONE audit event for
    # the loser's closure, never two, even though both threads reached
    # the closing code for the identical loser under the forced barrier.
    superseded_events = (
        verify_db.query(AuditEvent)
        .filter(AuditEvent.correlation_id == str(newer_id), AuditEvent.action == "view_as.superseded")
        .all()
    )
    assert len(superseded_events) == 1, (
        f"expected exactly one view_as.superseded audit event for the loser, got {len(superseded_events)} "
        "- a duplicate here means two concurrent callers both believed they performed the closure"
    )
    verify_db.close()
    cleanup()


def test_concurrent_start_view_as_calls_never_both_leave_a_usable_active_session():
    """
    End-to-end real-concurrency proof at the start_view_as level itself
    (not just its reconcile helper): two independent DB Sessions - each
    with its own real pooled connection to a dedicated file-backed SQLite
    database (see _build_isolated_concurrency_db's docstring for why
    `seeded["db"]`'s StaticPool engine is unsafe for this and was the
    actual cause of a raw sqlite3 IndexError in an earlier draft of this
    test) - two real OS threads, each calling the actual `start_view_as`
    route function directly (FastAPI's `@router.post` decorator returns
    the function object unchanged - calling it as a plain function with
    explicit `admin=`/`db=` kwargs bypasses only the HTTP/Depends
    plumbing, not any of its own logic) for the SAME admin with no
    existing session, racing on the identical "no existing active
    session" check this PR's concurrency fix protects.

    Not synchronized with an artificial barrier this time - run many
    trials instead (REPEATS below) so genuine, unforced OS-thread/SQLite-
    lock interleaving gets a real chance to produce the race on at least
    some trials, and the invariant under test is checked on every trial:
    it must hold regardless of which thread happens to "win" the
    scheduling, not just in the specific interleaving a hand-placed
    barrier would force. (The previous test already forces the exact
    window deterministically at the reconcile layer; this one additionally
    proves the full route-level flow built on top of it holds up under
    actual concurrent execution, not just under a synthetic single-point
    race.)
    """
    import threading

    from fastapi import HTTPException

    from app.api.v1.admin import StartViewAsRequest, start_view_as
    from app.models.user import User

    _engine, SessionLocal, ids, cleanup = _build_isolated_concurrency_db()
    admin_id, target_a_id, target_b_id = ids["admin"], ids["target_a"], ids["target_b"]

    REPEATS = 15
    for trial in range(REPEATS):
        # Clean slate each trial - end whatever is active from the previous
        # one so this trial starts from "no existing session" like the
        # other did, isolating each trial's own race.
        cleanup_db = SessionLocal()
        cleanup_db.query(ViewAsSession).filter(ViewAsSession.actor_user_id == admin_id).delete()
        cleanup_db.commit()
        cleanup_db.close()

        outcomes: dict[str, object] = {}

        # `outcomes` is a genuine per-trial closure variable (ruff B023),
        # but safely so: both threads are started and joined before the
        # next loop iteration ever reassigns it - there is no risk of a
        # thread from trial N writing into trial N+1's dict.
        def run(name: str, thread_db, target_id, reason):
            # Each thread fetches its OWN, properly-attached ORM objects
            # from its OWN session - never a detached object shared across
            # threads, which could raise on any lazy access start_view_as
            # happens to trigger.
            thread_admin = thread_db.query(User).filter(User.id == admin_id).one()
            payload = StartViewAsRequest(target_user_id=target_id, reason=reason)
            try:
                out = start_view_as(payload, admin=thread_admin, db=thread_db)
                outcomes[name] = ("ok", str(out.id), out.session_key)  # noqa: B023
            except HTTPException as exc:
                outcomes[name] = ("http_error", exc.status_code)  # noqa: B023
            except BaseException as exc:  # noqa: BLE001
                outcomes[name] = ("error", repr(exc))  # noqa: B023
            finally:
                thread_db.close()

        db_1, db_2 = SessionLocal(), SessionLocal()
        t1 = threading.Thread(target=run, args=("t1", db_1, target_a_id, f"race trial {trial} - 1"))
        t2 = threading.Thread(target=run, args=("t2", db_2, target_b_id, f"race trial {trial} - 2"))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert not t1.is_alive() and not t2.is_alive(), f"trial {trial}: a thread hung"
        for name, outcome in outcomes.items():
            assert outcome[0] in ("ok", "http_error"), f"trial {trial}/{name}: unexpected failure {outcome}"

        # The invariant under test, checked against real post-trial DB
        # state (never trusted from the in-process `outcomes` dict alone):
        # exactly one ACTIVE row for this admin once both requests have
        # fully completed - never zero (both successful-looking responses
        # dead), never two (both genuinely usable at once).
        verify_db = SessionLocal()
        active = (
            verify_db.query(ViewAsSession)
            .filter(ViewAsSession.actor_user_id == admin_id, ViewAsSession.ended_at.is_(None))
            .all()
        )
        assert len(active) == 1, f"trial {trial}: expected exactly 1 active session, found {len(active)}"
        the_active_id = str(active[0].id)

        # Of the two HTTP-level outcomes, at most one may be "ok" with a
        # session id that is STILL the active row above - i.e. no caller
        # that received a 201+session_key is left holding a key for a
        # session that is actually dead by the time both requests settle.
        ok_outcomes = [o for o in outcomes.values() if o[0] == "ok"]
        for _, session_id, session_key in ok_outcomes:
            assert session_key, f"trial {trial}: a successful response had no session_key"
            assert session_id == the_active_id, (
                f"trial {trial}: a caller received session_key for session {session_id}, "
                f"but the only active session is {the_active_id} - this would be a usable-looking "
                "key for a session that is actually already dead"
            )
        # At least one side must have succeeded (the race can never result
        # in BOTH being rejected - that would mean the admin can no longer
        # start any session at all).
        assert len(ok_outcomes) >= 1, f"trial {trial}: neither concurrent request succeeded: {outcomes}"
        verify_db.close()

    cleanup()


def test_expired_session_sweep_closes_only_expired_rows_and_is_idempotent(seeded):
    """Built directly at the DB level (not via the HTTP endpoint) so the
    sweep's own behavior is isolated from start_view_as's inline
    close-before-block check, which would otherwise clean up the stale row
    itself before the sweep gets a chance to."""
    from app.services.view_as_lifecycle import close_expired_view_as_sessions

    db = seeded["db"]
    actor = seeded["users"]["admin"].id
    now = datetime.now(UTC)

    expired_row = ViewAsSession(
        actor_user_id=actor, target_user_id=seeded["users"]["client_user_a"].id,
        target_kind="PROVISIONED", reason="stale", started_at=now - timedelta(minutes=40),
        expires_at=now - timedelta(minutes=10), session_key_hash="expired-key",
    )
    active_row = ViewAsSession(
        actor_user_id=actor, target_user_id=seeded["users"]["manager_team_b"].id,
        target_kind="PROVISIONED", reason="still active", started_at=now - timedelta(minutes=5),
        expires_at=now + timedelta(minutes=25), session_key_hash="active-key",
    )
    db.add_all([expired_row, active_row])
    db.commit()

    closed_first = close_expired_view_as_sessions(db)
    assert {str(s.id) for s in closed_first} == {str(expired_row.id)}

    db.refresh(expired_row)
    db.refresh(active_row)
    assert expired_row.ended_at is not None and expired_row.ended_reason == "expired"
    assert active_row.ended_at is None  # untouched - still active

    closed_second = close_expired_view_as_sessions(db)
    assert closed_second == []  # idempotent - nothing left to close


def test_expired_session_sweep_is_scoped_per_actor_when_requested(seeded):
    """The same helper start_view_as uses (scoped to one actor) must never
    let one admin's stale row affect a different admin's query - proven
    directly at the service layer since only one seeded identity is a
    Portal Administrator."""
    from app.services.view_as_lifecycle import close_expired_view_as_sessions

    db = seeded["db"]
    actor_a = seeded["users"]["admin"].id
    actor_b = seeded["users"]["manager_wide_a"].id
    now = datetime.now(UTC)

    row_a = ViewAsSession(
        actor_user_id=actor_a, target_user_id=seeded["users"]["client_user_a"].id,
        target_kind="PROVISIONED", reason="a", started_at=now - timedelta(minutes=40),
        expires_at=now - timedelta(minutes=10), session_key_hash="x",
    )
    row_b = ViewAsSession(
        actor_user_id=actor_b, target_user_id=seeded["users"]["client_user_a"].id,
        target_kind="PROVISIONED", reason="b", started_at=now - timedelta(minutes=40),
        expires_at=now - timedelta(minutes=10), session_key_hash="y",
    )
    db.add_all([row_a, row_b])
    db.commit()

    closed = close_expired_view_as_sessions(db, actor_user_id=actor_a)
    assert {str(s.id) for s in closed} == {str(row_a.id)}

    db.refresh(row_a)
    db.refresh(row_b)
    assert row_a.ended_at is not None
    assert row_b.ended_at is None  # a different actor's expired row is untouched by a scoped call


def test_write_route_refused_while_viewing_as(client_factory, seeded):
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id
    session = _start_view_as(admin_client, str(target))
    key = session["session_key"]

    resp = admin_client.patch(
        f"/api/v1/admin/users/{seeded['users']['manager_wide_a'].id}/active",
        json={"is_active": False},
        headers={"X-View-As-Session": key},
    )
    assert resp.status_code == 403

    # The same write succeeds once no session key is presented (view-as
    # is request-scoped, not a global lock).
    resp_ok = admin_client.patch(
        f"/api/v1/admin/users/{seeded['users']['manager_wide_a'].id}/active", json={"is_active": True}
    )
    assert resp_ok.status_code == 200


def test_session_expiry_auto_exits_and_is_audited(client_factory, seeded):
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id
    session = _start_view_as(admin_client, str(target))
    key = session["session_key"]

    db = seeded["db"]
    row = db.query(ViewAsSession).filter(ViewAsSession.id == uuid.UUID(session["id"])).one()
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    resp = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": key})
    assert "Amaya Wickrama" in {row["display_name"] for row in resp.json()}  # fell back to admin's own scope

    db.refresh(row)
    assert row.ended_at is not None
    assert row.ended_reason == "expired"

    from app.models.audit import AuditEvent

    actions = {e.action for e in db.query(AuditEvent).filter(AuditEvent.correlation_id == str(row.id)).all()}
    assert "view_as.expired" in actions


def test_me_viewing_as_reflects_only_the_current_requests_header(client_factory, seeded):
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id
    session = _start_view_as(admin_client, str(target))
    key = session["session_key"]

    without_header = admin_client.get("/api/v1/me").json()
    assert without_header["viewing_as"] is None
    assert without_header["is_portal_admin"] is True

    with_header = admin_client.get("/api/v1/me", headers={"X-View-As-Session": key}).json()
    assert with_header["viewing_as"] is not None
    assert with_header["viewing_as"]["target_email"] == "cu.a@example.com"
    assert with_header["viewing_as"]["actor_email"] == "admin@example.com"
    assert with_header["is_portal_admin"] is False
    assert with_header["client_scope_kind"] == "client"


def test_exit_view_ends_the_session(client_factory, seeded):
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id
    session = _start_view_as(admin_client, str(target))
    key = session["session_key"]

    end = admin_client.delete(f"/api/v1/admin/view-as/{session['id']}")
    assert end.status_code == 204

    resp = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": key})
    assert "Amaya Wickrama" in {row["display_name"] for row in resp.json()}


# --- the 8 required test-role targets ---------------------------------------


def _scoped_names(admin_client, key: str) -> set[str]:
    resp = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": key})
    assert resp.status_code == 200
    return {row["display_name"] for row in resp.json()}


def test_view_as_client_user(client_factory, seeded):
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["client_user_a"].id))
    assert _scoped_names(admin_client, session["session_key"]) == {"Nadia Silva", "Tharindu Perera"}


def test_view_as_client_manager_client_wide(client_factory, seeded):
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["manager_wide_a"].id))
    assert _scoped_names(admin_client, session["session_key"]) == {"Nadia Silva", "Tharindu Perera"}


def test_view_as_client_manager_team_scoped(client_factory, seeded):
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["manager_team_b"].id))
    assert _scoped_names(admin_client, session["session_key"]) == {"Chamari Fernando"}


def test_view_as_diji_cs(client_factory, seeded):
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["diji_cs_ab"].id))
    assert _scoped_names(admin_client, session["session_key"]) == {
        "Nadia Silva", "Tharindu Perera", "Chamari Fernando", "Ruwan Jayasuriya",
    }


def test_view_as_diji_bp_is_rejected_scope_less(client_factory, seeded):
    """
    employee_bp_assignments was removed entirely - a user seeded as
    "diji_bp" has no relationship mechanism at all and no effective
    scope. Fail-closed target-eligibility (Dev derived-access UX/auth
    corrections) now rejects starting View-As for a genuinely scope-less
    target outright, rather than silently starting a session that shows
    nothing.
    """
    admin_client = client_factory("admin")
    resp = admin_client.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["diji_bp"].id), "reason": "trying anyway"},
    )
    assert resp.status_code == 400
    assert "no effective portal scope" in resp.json()["detail"]


def test_view_as_no_active_relationship_is_rejected_scope_less(client_factory, seeded):
    admin_client = client_factory("admin")
    resp = admin_client.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["no_relationship"].id), "reason": "trying anyway"},
    )
    assert resp.status_code == 400
    assert "no effective portal scope" in resp.json()["detail"]


def test_view_as_revoked_relationship_is_rejected_scope_less(client_factory, seeded):
    """A REVOKED-only relationship contributes nothing to compute_scope,
    so this target is scope-less too and is rejected the same way."""
    admin_client = client_factory("admin")
    resp = admin_client.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(seeded["users"]["revoked_client_user_a"].id), "reason": "trying anyway"},
    )
    assert resp.status_code == 400
    assert "no effective portal scope" in resp.json()["detail"]


def test_view_as_another_portal_admin(client_factory, seeded):
    """Portal-Admin-to-Portal-Admin is allowed but never grants MORE than the target's own real scope."""
    db = seeded["db"]
    from app.models.user import User

    other_admin = User(
        entra_object_id="other-admin-oid", email="other.admin@example.com",
        email_normalized="other.admin@example.com", is_portal_admin=True,
    )
    db.add(other_admin)
    db.commit()

    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(other_admin.id))
    resp = admin_client.get("/api/v1/staff", headers={"X-View-As-Session": session["session_key"]})
    assert resp.status_code == 200
    # The target IS a real admin, so the effective scope is genuinely
    # global too - not an escalation, since that's their real access.
    assert "Amaya Wickrama" in {row["display_name"] for row in resp.json()}


# --- Dev derived-access UX/authorization corrections: View-As for a -------
# --- derived-only target (no direct user_client_assignments row) ----------


def test_view_as_derived_business_partner_uses_target_bp_scope(client_factory, seeded, derived_access_flags_on):
    """
    A derived-only Business Partner (no direct client relationship at
    all) must be a valid View-As target, and the effective scope while
    viewing them must be exactly their derived BP scope - not the
    admin's own, and not rejected as "no active client relationship".
    """
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    _bp_grant(db, bp_user, report)

    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(bp_user.id))
    assert _scoped_names(admin_client, session["session_key"]) == {"Nadia Silva"}

    me_while_viewing = admin_client.get(
        "/api/v1/me", headers={"X-View-As-Session": session["session_key"]}
    ).json()
    assert me_while_viewing["is_portal_admin"] is False
    assert me_while_viewing["is_business_partner"] is True
    assert me_while_viewing["client_scope_kind"] == "employee"


def test_view_as_derived_client_manager_uses_target_cm_scope(client_factory, seeded, derived_access_flags_on):
    """A derived-only (team-scoped) Client Manager must be a valid View-As
    target and show exactly their derived CM scope."""
    db = seeded["db"]
    cm_user = seeded["users"]["diji_bp"]
    client_a = seeded["clients"]["a"]
    _cm_grant(db, cm_user, client_a)

    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(cm_user.id))

    me_while_viewing = admin_client.get(
        "/api/v1/me", headers={"X-View-As-Session": session["session_key"]}
    ).json()
    assert me_while_viewing["is_portal_admin"] is False
    assert len(me_while_viewing["client_relationships"]) == 1
    assert me_while_viewing["client_relationships"][0]["source"] == "DERIVED_BAMBOOHR"
    assert me_while_viewing["client_relationships"][0]["client_id"] == str(client_a.id)


def test_view_as_rejects_inactive_target(client_factory, seeded):
    target = seeded["users"]["client_user_a"]
    target.is_active = False
    seeded["db"].commit()

    admin_client = client_factory("admin")
    resp = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target.id), "reason": "trying anyway"}
    )
    assert resp.status_code == 400
    assert "not active" in resp.json()["detail"]


def test_view_as_rejects_quarantined_target(client_factory, seeded, derived_access_flags_on):
    """A quarantined identity is rejected even though it otherwise has a
    real direct relationship - fail-closed takes priority."""
    target = seeded["users"]["client_user_a"]
    target.derived_access_quarantined_at = datetime.now(UTC)
    seeded["db"].commit()

    admin_client = client_factory("admin")
    resp = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target.id), "reason": "trying anyway"}
    )
    assert resp.status_code == 400
    assert "quarantined" in resp.json()["detail"]
