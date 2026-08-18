"""
Gate 5 admin relationship-management endpoint tests: grant/revoke
CLIENT_USER/CLIENT_MANAGER/DIJI_CS relationships, team-member same-client
validation, BP assignment grant/revoke, and audit/sync-run visibility.
Every mutating endpoint requires Portal Admin (FLOW.md §13 case 10).
"""
from app.models.assignment import CLIENT_USER


def test_non_admin_cannot_manage_relationships(client_factory, seeded):
    client = client_factory("client_user_a")
    user = seeded["users"]["diji_bp"]
    target_client = seeded["clients"]["c"]

    response = client.post(
        "/api/v1/admin/user-client-assignments",
        json={"user_id": str(user.id), "client_id": str(target_client.id), "assignment_type": CLIENT_USER},
    )
    assert response.status_code == 403


def test_admin_can_grant_and_idempotently_regrant_a_relationship(client_factory, seeded):
    client = client_factory("admin")
    user = seeded["users"]["diji_bp"]
    target_client = seeded["clients"]["c"]

    first = client.post(
        "/api/v1/admin/user-client-assignments",
        json={"user_id": str(user.id), "client_id": str(target_client.id), "assignment_type": CLIENT_USER},
    )
    assert first.status_code == 201
    first_id = first.json()["id"]

    second = client.post(
        "/api/v1/admin/user-client-assignments",
        json={"user_id": str(user.id), "client_id": str(target_client.id), "assignment_type": CLIENT_USER},
    )
    assert second.status_code == 201
    assert second.json()["id"] == first_id  # idempotent, not duplicated


def test_admin_can_revoke_a_relationship(client_factory, seeded):
    client = client_factory("admin")
    relationships = client.get("/api/v1/admin/relationships").json()
    active = next(r for r in relationships if r["status"] == "ACTIVE")

    response = client.patch(f"/api/v1/admin/user-client-assignments/{active['id']}", json={"status": "REVOKED"})
    assert response.status_code == 200
    assert response.json()["status"] == "REVOKED"


def test_team_member_must_match_manager_client(client_factory, seeded):
    client = client_factory("admin")

    relationships = client.get("/api/v1/admin/relationships").json()
    team_scoped = next(r for r in relationships if r["manager_scope"] == "TEAM_SCOPED" and r["status"] == "ACTIVE")

    out_of_scope_employee = seeded["employees"]["a1"].id  # belongs to Client A, manager relationship is for Client B

    response = client.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": team_scoped["id"], "employee_id": str(out_of_scope_employee)},
    )
    assert response.status_code == 400


def test_team_member_same_client_succeeds(client_factory, seeded):
    client = client_factory("admin")

    relationships = client.get("/api/v1/admin/relationships").json()
    team_scoped = next(
        r
        for r in relationships
        if r["manager_scope"] == "TEAM_SCOPED"
        and r["status"] == "ACTIVE"
        and r["user_email"] == seeded["users"]["manager_team_b"].email
    )

    same_client_employee = seeded["employees"]["b2"].id  # Beta Logistics, not yet on the team

    response = client.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": team_scoped["id"], "employee_id": str(same_client_employee)},
    )
    assert response.status_code == 201

    # And that new team member is now visible to the manager.
    manager_client = client_factory("manager_team_b")
    staff = manager_client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert names == {"Chamari Fernando", "Ruwan Jayasuriya"}


def test_bp_assignment_grant_and_revoke(client_factory, seeded):
    client = client_factory("admin")
    bp_user = seeded["users"]["diji_bp"]
    employee = seeded["employees"]["a2"]

    grant = client.post(
        "/api/v1/admin/employee-bp-assignments", json={"user_id": str(bp_user.id), "employee_id": str(employee.id)}
    )
    assert grant.status_code == 201
    assignment_id = grant.json()["id"]

    bp_client = client_factory("diji_bp")
    staff = bp_client.get("/api/v1/staff").json()
    names = {row["display_name"] for row in staff}
    assert "Tharindu Perera" in names  # emp_a2

    # client_factory shares one global FastAPI dependency-override table, so
    # switching identity for bp_client above also changed what `client`
    # resolves to — re-select the admin identity before the next admin call.
    admin_client = client_factory("admin")
    revoke = admin_client.patch(f"/api/v1/admin/employee-bp-assignments/{assignment_id}", json={"status": "REVOKED"})
    assert revoke.status_code == 200

    bp_client_after = client_factory("diji_bp")
    staff_after = bp_client_after.get("/api/v1/staff").json()
    names_after = {row["display_name"] for row in staff_after}
    assert "Tharindu Perera" not in names_after


def test_audit_events_recorded_for_admin_mutations(client_factory, seeded):
    client = client_factory("admin")
    user = seeded["users"]["diji_bp"]
    target_client = seeded["clients"]["c"]

    client.post(
        "/api/v1/admin/user-client-assignments",
        json={"user_id": str(user.id), "client_id": str(target_client.id), "assignment_type": CLIENT_USER},
    )

    events = client.get("/api/v1/admin/audit-events").json()
    actions = {e["action"] for e in events}
    assert "user_client_assignment.grant" in actions


def test_sync_runs_listable_by_admin_only(client_factory):
    admin_client = client_factory("admin")
    assert admin_client.get("/api/v1/admin/sync-runs").status_code == 200

    non_admin_client = client_factory("client_user_a")
    assert non_admin_client.get("/api/v1/admin/sync-runs").status_code == 403
