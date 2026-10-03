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


def test_override_atomically_ends_existing_and_starts_new_session(client_factory, seeded):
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
