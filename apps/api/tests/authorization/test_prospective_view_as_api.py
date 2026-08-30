"""
Dev derived-access UX/authorization corrections, Task 5: the admin-facing
HTTP surface for pre-login View-As preview - GET /admin/view-as/candidates
and the target_email branch of POST /admin/view-as, plus /me's handling of
a PROSPECTIVE session. compute_prospective_scope()'s own scope-shape unit
tests live in tests/authorization/test_prospective_scope.py; this file
proves the endpoints wire it up correctly and fail closed exactly the same
way the ordinary PROVISIONED path does.
"""
from datetime import UTC, datetime

from app.models.assignment import CLIENT_USER
from app.models.client_manager import EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.preassignment import STATUS_APPROVED, PortalPreassignment
from app.services.provisioning import PORTAL_ADMIN_ROLE


def _start(admin_client, **payload):
    payload.setdefault("reason", "Task 5 preview")
    return admin_client.post("/api/v1/admin/view-as", json=payload)


# --------------------------------------------------------------------------
# POST /admin/view-as - target_email
# --------------------------------------------------------------------------


def test_rejects_when_neither_target_field_given(client_factory, seeded):
    resp = _start(client_factory("admin"))
    assert resp.status_code == 400
    assert "exactly one" in resp.json()["detail"]


def test_rejects_when_both_target_fields_given(client_factory, seeded):
    resp = _start(
        client_factory("admin"),
        target_user_id=str(seeded["users"]["client_user_a"].id),
        target_email="cu.a@example.com",
    )
    assert resp.status_code == 400
    assert "exactly one" in resp.json()["detail"]


def test_target_email_for_an_already_provisioned_user_starts_an_ordinary_provisioned_session(
    client_factory, seeded
):
    """An email that already resolves to a `users` row is never treated as
    prospective - it starts an ordinary PROVISIONED session, identical to
    passing target_user_id directly."""
    resp = _start(client_factory("admin"), target_email="cu.a@example.com")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["is_prospective"] is False
    assert body["target_kind"] == "PROVISIONED"
    assert body["target_user_id"] == str(seeded["users"]["client_user_a"].id)
    assert body["target_email"] == "cu.a@example.com"


def test_target_email_for_a_never_logged_in_bp_starts_a_prospective_session(client_factory, seeded):
    """emp_a1.manager_email = 'bp.manager@example.com' (conftest) - no
    `users` row exists for that email."""
    resp = _start(client_factory("admin"), target_email="bp.manager@example.com")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["is_prospective"] is True
    assert body["target_kind"] == "PROSPECTIVE"
    assert body["target_user_id"] is None
    assert body["target_email"] == "bp.manager@example.com"
    assert body["session_key"]


def test_target_email_with_no_source_relationship_is_rejected(client_factory, seeded):
    resp = _start(client_factory("admin"), target_email="totally-unrelated@example.com")
    assert resp.status_code == 400
    assert "no eligible" in resp.json()["detail"]


def test_target_email_portal_admin_only_preassignment_is_rejected(client_factory, seeded):
    """
    Approved review correction: prospective PORTAL_ADMIN preview is not
    supported. Never silently starts a session with is_portal_admin=True -
    rejected outright with a clear reason.
    """
    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="future.admin@example.com",
            email_normalized="future.admin@example.com",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    resp = _start(client_factory("admin"), target_email="future.admin@example.com")
    assert resp.status_code == 400
    assert "Portal Admin preview is not supported" in resp.json()["detail"]


def test_target_email_client_user_preassignment_starts_a_prospective_session(client_factory, seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    db.add(
        PortalPreassignment(
            email="future.user@example.com",
            email_normalized="future.user@example.com",
            intended_role=CLIENT_USER,
            client_id_hint=str(client_a.id),
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    resp = _start(client_factory("admin"), target_email="future.user@example.com")
    assert resp.status_code == 201, resp.text
    assert resp.json()["is_prospective"] is True


def test_a_second_admin_own_portal_admin_by_email_still_routes_provisioned(client_factory, seeded):
    """
    A real, already-provisioned Portal Admin's own View-As-ability is
    unaffected by the PORTAL_ADMIN-preview restriction - target_email
    resolving to an existing admin `users` row always takes the ordinary
    PROVISIONED path, never compute_prospective_scope at all.
    """
    from app.models.user import User

    db = seeded["db"]
    other_admin = User(
        entra_object_id="other-admin-oid",
        email="other.admin@example.com",
        email_normalized="other.admin@example.com",
        is_portal_admin=True,
    )
    db.add(other_admin)
    db.commit()

    resp = _start(client_factory("admin"), target_email="other.admin@example.com")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["is_prospective"] is False
    assert body["target_user_id"] == str(other_admin.id)


# --------------------------------------------------------------------------
# /me under a PROSPECTIVE session
# --------------------------------------------------------------------------


def test_me_under_a_prospective_session_shows_the_previewed_identity_with_null_user_id(
    client_factory, seeded
):
    admin_client = client_factory("admin")
    start = _start(admin_client, target_email="bp.manager@example.com")
    key = start.json()["session_key"]

    body = admin_client.get("/api/v1/me", headers={"X-View-As-Session": key}).json()
    assert body["user_id"] is None
    assert body["email"] == "bp.manager@example.com"
    assert body["is_portal_admin"] is False
    assert body["is_business_partner"] is True
    assert body["visible_employee_count"] == 1
    assert body["viewing_as"]["is_prospective"] is True
    assert body["viewing_as"]["target_email"] == "bp.manager@example.com"
    assert body["viewing_as"]["actor_email"] == "admin@example.com"

    # Exiting the session restores the admin's own real identity/scope.
    admin_client.delete(f"/api/v1/admin/view-as/{start.json()['id']}")
    after_exit = admin_client.get("/api/v1/me", headers={"X-View-As-Session": key}).json()
    assert after_exit["user_id"] == str(seeded["users"]["admin"].id)
    assert after_exit["viewing_as"] is None


def test_prospective_session_never_writes_a_users_row_or_a_derived_grant(client_factory, seeded):
    from app.models.derived_access import DerivedAccessGrant
    from app.models.user import User

    db = seeded["db"]
    users_before = db.query(User).count()
    grants_before = db.query(DerivedAccessGrant).count()

    admin_client = client_factory("admin")
    start = _start(admin_client, target_email="bp.manager@example.com")
    key = start.json()["session_key"]
    admin_client.get("/api/v1/me", headers={"X-View-As-Session": key})
    admin_client.get("/api/v1/staff", headers={"X-View-As-Session": key})

    assert db.query(User).count() == users_before
    assert db.query(DerivedAccessGrant).count() == grants_before


# --------------------------------------------------------------------------
# GET /admin/view-as/candidates
# --------------------------------------------------------------------------


def test_candidates_endpoint_requires_admin(client_factory, seeded):
    resp = client_factory("client_user_a").get("/api/v1/admin/view-as/candidates")
    assert resp.status_code == 403


def test_candidates_includes_bp_and_cm_source_identities(client_factory, seeded):
    db = seeded["db"]
    now = datetime.now(UTC)
    client_a = seeded["clients"]["a"]
    managed_emp = seeded["employees"]["a1"]
    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=managed_emp.id, client_id=client_a.id).one()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id,
            client_manager_id=seeded["client_managers"]["a"].id,
            source_key=f"{eca.id}:candidates-test",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.commit()

    resp = client_factory("admin").get("/api/v1/admin/view-as/candidates")
    rows = {r["email_normalized"]: r for r in resp.json()}

    bp_row = rows["bp.manager@example.com"]
    assert bp_row["eligible"] is True
    assert "BUSINESS_PARTNER" in bp_row["roles"]
    assert bp_row["has_logged_in"] is False
    assert bp_row["target_user_id"] is None
    assert bp_row["represented_employee_count"] == 1

    cm_row = rows["cm.acme@example.com"]
    assert cm_row["eligible"] is True
    assert "CLIENT_MANAGER" in cm_row["roles"]
    assert cm_row["represented_client_count"] == 1

    # already-provisioned users appear too, with has_logged_in=True
    provisioned_row = rows["cu.a@example.com"]
    assert provisioned_row["has_logged_in"] is True
    assert provisioned_row["target_user_id"] == str(seeded["users"]["client_user_a"].id)
    assert provisioned_row["eligible"] is True


def test_candidates_excludes_portal_admin_only_preassignment_entirely(client_factory, seeded):
    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="future.admin@example.com",
            email_normalized="future.admin@example.com",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    rows = client_factory("admin").get("/api/v1/admin/view-as/candidates").json()
    assert "future.admin@example.com" not in {r["email_normalized"] for r in rows}


def test_candidates_filters_by_query_string(client_factory, seeded):
    rows = client_factory("admin").get("/api/v1/admin/view-as/candidates?q=bp.manager").json()
    emails = {r["email_normalized"] for r in rows}
    assert emails == {"bp.manager@example.com"}


def test_candidates_a_scope_less_provisioned_user_is_listed_as_ineligible(client_factory, seeded):
    resp = client_factory("admin").get("/api/v1/admin/view-as/candidates")
    rows = {r["email_normalized"]: r for r in resp.json()}
    row = rows["orphan@example.com"]  # seeded["users"]["no_relationship"]
    assert row["eligible"] is False
    assert row["ineligible_reason"] == "no_effective_scope"
