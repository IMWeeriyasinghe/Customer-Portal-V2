"""
FLOW.md §13 mandatory authorization tests. Each test is numbered to match
the spec's list so gaps are easy to spot. Cases 14 and 15 are sync-behavior
requirements (repeated-sync idempotency, transient-upstream-failure
resilience) that depend on the Gate 3 BambooHR sync pipeline, which does
not exist yet — they are marked xfail with a reason pointing at Gate 3,
not silently omitted.
"""
import uuid

import pytest

from app.repositories.assignments import grant_client_assignment


# 1. Unauthenticated request → 401.
def test_case_01_unauthenticated_request_is_401(client_factory):
    client = client_factory(None)
    response = client.get("/api/v1/me")
    assert response.status_code == 401


# 2. Authenticated user with no active relationship → empty/denied scope, never global data.
def test_case_02_no_relationship_user_sees_empty_scope(client_factory):
    client = client_factory("no_relationship")
    me = client.get("/api/v1/me").json()
    assert me["is_portal_admin"] is False
    assert me["client_relationships"] == []
    assert me["visible_client_count"] == 0
    assert me["visible_employee_count"] == 0

    staff = client.get("/api/v1/staff").json()
    assert staff == []


# 3. Client User for Client A cannot access Client B, including by altering a query parameter.
def test_case_03_client_user_cannot_widen_scope_via_query_param(client_factory, seeded):
    client = client_factory("client_user_a")

    staff = client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert names == {"Nadia Silva", "Tharindu Perera"}  # only Client A's employees

    client_b_id = seeded["clients"]["b"].id
    filtered = client.get(f"/api/v1/staff?client_id={client_b_id}").json()
    assert filtered == []  # never widened by the query param

    out_of_scope_employee = seeded["employees"]["b1"].id
    detail = client.get(f"/api/v1/staff/{out_of_scope_employee}")
    assert detail.status_code == 404


# 4. Diji CS with Clients A and B sees both, not Client C.
def test_case_04_diji_cs_sees_assigned_clients_only(client_factory):
    client = client_factory("diji_cs_ab")
    staff = client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert names == {"Nadia Silva", "Tharindu Perera", "Chamari Fernando", "Ruwan Jayasuriya"}
    assert "Amaya Wickrama" not in names  # Client C


# 5. Client-wide Manager sees current employees of that client only.
def test_case_05_client_wide_manager_sees_current_client_employees(client_factory):
    client = client_factory("manager_wide_a")
    staff = client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert names == {"Nadia Silva", "Tharindu Perera"}


# 6. Team-scoped Manager sees only explicitly related employees.
def test_case_06_team_scoped_manager_sees_only_explicit_team(client_factory):
    client = client_factory("manager_team_b")
    staff = client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert names == {"Chamari Fernando"}  # not Ruwan Jayasuriya, same client but not on the team


# 7. Team-scoped Manager with no team sees zero employees (never the whole client).
def test_case_07_team_scoped_manager_with_empty_team_sees_nothing(client_factory):
    client = client_factory("manager_team_empty_b")
    staff = client.get("/api/v1/staff").json()
    assert staff == []


# 8. Diji BP sees only actively assigned employees.
def test_case_08_diji_bp_sees_only_assigned_employees(client_factory):
    client = client_factory("diji_bp")
    staff = client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert names == {"Nadia Silva"}


# 9. Expired/revoked relationships grant no access.
def test_case_09_revoked_relationship_grants_no_access(client_factory):
    client = client_factory("revoked_client_user_a")
    me = client.get("/api/v1/me").json()
    assert me["client_relationships"] == []
    staff = client.get("/api/v1/staff").json()
    assert staff == []


# 10. Portal Admin can access admin APIs; non-admin receives 403.
def test_case_10_admin_api_requires_portal_admin(client_factory, seeded):
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id
    response = admin_client.post("/api/v1/admin/view-as", json={"target_user_id": str(target), "reason": "support ticket #123"})
    assert response.status_code == 201

    non_admin_client = client_factory("client_user_a")
    response = non_admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target), "reason": "trying anyway"}
    )
    assert response.status_code == 403


# 11. View-as creates/ends an audit session and never changes authenticated actor identity.
def test_case_11_view_as_lifecycle_is_audited_and_actor_never_changes(client_factory, seeded):
    admin_client = client_factory("admin")
    target = seeded["users"]["client_user_a"].id

    start = admin_client.post("/api/v1/admin/view-as", json={"target_user_id": str(target), "reason": "audit test"})
    assert start.status_code == 201
    session_id = start.json()["id"]
    assert start.json()["actor_user_id"] == str(seeded["users"]["admin"].id)

    # The admin's own /me identity is unaffected by starting view-as.
    me_after_start = admin_client.get("/api/v1/me").json()
    assert me_after_start["user_id"] == str(seeded["users"]["admin"].id)
    assert me_after_start["is_portal_admin"] is True

    end = admin_client.delete(f"/api/v1/admin/view-as/{session_id}")
    assert end.status_code == 204

    from app.models.audit import AuditEvent

    actions = {e.action for e in seeded["db"].query(AuditEvent).all()}
    assert {"view_as.start", "view_as.end"} <= actions


# 12. Invalid target IDs, guessed IDs, and detail endpoints enforce identical scope.
def test_case_12_nonexistent_and_out_of_scope_ids_are_indistinguishable(client_factory, seeded):
    client = client_factory("client_user_a")

    nonexistent = client.get(f"/api/v1/staff/{uuid.uuid4()}")
    out_of_scope = client.get(f"/api/v1/staff/{seeded['employees']['c1'].id}")

    assert nonexistent.status_code == 404
    assert out_of_scope.status_code == 404
    assert nonexistent.json() == out_of_scope.json()


# 13. Duplicate active relationship creation is rejected or idempotently resolved.
def test_case_13_duplicate_active_relationship_is_idempotent(seeded):
    db = seeded["db"]
    user = seeded["users"]["diji_bp"]
    client = seeded["clients"]["c"]

    first, created_first = grant_client_assignment(
        db, user_id=user.id, client_id=client.id, assignment_type="CLIENT_USER"
    )
    second, created_second = grant_client_assignment(
        db, user_id=user.id, client_id=client.id, assignment_type="CLIENT_USER"
    )

    assert created_first is True
    assert created_second is False
    assert first.id == second.id


# 14. Repeated sync does not duplicate employee, assignment, leave, or client records.
@pytest.mark.xfail(reason="Depends on the Gate 3 BambooHR sync pipeline, not yet built.", strict=False)
def test_case_14_repeated_sync_is_idempotent():
    raise NotImplementedError("Covered by Gate 3 fixture-based sync tests once the sync pipeline exists.")


# 15. Temporary upstream failure does not erase valid assignments or verified identities.
@pytest.mark.xfail(reason="Depends on the Gate 3 BambooHR sync pipeline, not yet built.", strict=False)
def test_case_15_transient_upstream_failure_preserves_existing_state():
    raise NotImplementedError("Covered by Gate 3 fixture-based sync tests once the sync pipeline exists.")
