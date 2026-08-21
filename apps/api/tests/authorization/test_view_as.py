"""
UAT Round 3 §6 - real, server-enforced View-As. Proves the effective
scope actually changes (not merely that a ViewAsSession row exists), that
it is bound to the initiating session's key (not just actor_user_id), is
time-limited, refuses admin writes while active, and covers all 8
required test-role targets using the existing seeded relationships.
"""
import uuid
from datetime import UTC, datetime, timedelta

from app.models.view_as import ViewAsSession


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


def test_view_as_diji_bp(client_factory, seeded):
    """employee_bp_assignments was removed entirely - a user seeded as
    "diji_bp" has no relationship mechanism at all and is scoped to
    nothing, same as any other unrelated user."""
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["diji_bp"].id))
    assert _scoped_names(admin_client, session["session_key"]) == set()


def test_view_as_no_active_relationship(client_factory, seeded):
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["no_relationship"].id))
    assert _scoped_names(admin_client, session["session_key"]) == set()


def test_view_as_revoked_relationship(client_factory, seeded):
    admin_client = client_factory("admin")
    session = _start_view_as(admin_client, str(seeded["users"]["revoked_client_user_a"].id))
    assert _scoped_names(admin_client, session["session_key"]) == set()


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
