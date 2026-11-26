"""
v2.11.0 mandatory test correction (approved plan, Part 3): isolated
granular-permission-matrix tests for the ORIGINAL post-login
manager-employee-assignments endpoints - previously only exercised by a
single "no permission -> 403" test and otherwise only ever run as a full
admin. Mirrors the proven pattern already used for the newer preassignment
(pre-login) mirror in test_preassignment_team_exclusion_endpoints.py.

Covers, for each of GET /manager-employee-assignments, POST
/manager-employee-assignments, GET .../effective-team, POST .../hide and
POST .../restore: view-only, assignments-only, exclusions-only, full
(legacy team_assignments.manage), and no-permission personas.
"""
from app.models.assignment import STATUS_ACTIVE, ManagerEmployeeAssignment
from app.models.employee import EmployeeClientAssignment
from app.models.rbac import UserPermissionGrant
from tests.authorization.test_team_member_overrides import _link_bamboo_manager_to_employee, _team_b_assignment


def _grant(db, user, key: str):
    db.add(UserPermissionGrant(user_id=user.id, permission_key=key, reason="test"))
    db.commit()


def _make_b2_bamboo_derived(seeded):
    """Local equivalent of test_team_member_overrides.py's
    team_b_bamboo_emp_b2 fixture, called directly rather than imported as a
    cross-module pytest fixture (which ruff flags as a name redefinition
    once it's also used as a parameter name here)."""
    db = seeded["db"]
    eca_b2 = (
        db.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.employee_id == seeded["employees"]["b2"].id)
        .one()
    )
    _link_bamboo_manager_to_employee(
        db,
        client=seeded["clients"]["b"],
        manager_user=seeded["users"]["manager_team_b"],
        employee_client_assignment=eca_b2,
        key="matrix-team-b-emp-b2",
    )


def _portal_only_assignment(seeded):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1 = seeded["employees"]["b1"].id
    mea = (
        db.query(ManagerEmployeeAssignment)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == assignment.id,
            ManagerEmployeeAssignment.employee_id == b1,
            ManagerEmployeeAssignment.status == STATUS_ACTIVE,
        )
        .one()
    )
    return assignment, b1, mea


# --------------------------------------------------------------------------- #
# GET /manager-employee-assignments (list)                                  #
# --------------------------------------------------------------------------- #


def test_list_requires_a_relevant_permission(client_factory, seeded):
    client = client_factory("no_relationship")
    resp = client.get("/api/v1/admin/manager-employee-assignments")
    assert resp.status_code == 403


def test_list_view_only_key_is_sufficient(client_factory, seeded):
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.view")
    client = client_factory("no_relationship")
    assert client.get("/api/v1/admin/manager-employee-assignments").status_code == 200


def test_list_legacy_team_assignments_manage_still_works(client_factory, seeded):
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage")
    client = client_factory("no_relationship")
    assert client.get("/api/v1/admin/manager-employee-assignments").status_code == 200


# --------------------------------------------------------------------------- #
# POST /manager-employee-assignments (create / "Add to team")               #
# --------------------------------------------------------------------------- #


def test_create_requires_manage_assignments_not_view(client_factory, seeded):
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.view")
    client = client_factory("no_relationship")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": str(assignment.id), "employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 403


def test_create_with_manage_assignments_key_succeeds(client_factory, seeded):
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_assignments")
    client = client_factory("no_relationship")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": str(assignment.id), "employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 201, resp.text


def test_create_with_exclusions_only_key_is_403(client_factory, seeded):
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    client = client_factory("no_relationship")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": str(assignment.id), "employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 403


def test_create_legacy_team_assignments_manage_still_works(client_factory, seeded):
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage")
    client = client_factory("no_relationship")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": str(assignment.id), "employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 201, resp.text


# --------------------------------------------------------------------------- #
# PATCH /manager-employee-assignments/{id} (revoke / "Remove")              #
# --------------------------------------------------------------------------- #


def test_revoke_requires_manage_assignments_not_exclusions(client_factory, seeded):
    _, _b1, mea = _portal_only_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    client = client_factory("no_relationship")
    resp = client.patch(
        f"/api/v1/admin/manager-employee-assignments/{mea.id}", json={"status": "REVOKED"}
    )
    assert resp.status_code == 403


def test_revoke_with_manage_assignments_key_succeeds(client_factory, seeded):
    _, _b1, mea = _portal_only_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_assignments")
    client = client_factory("no_relationship")
    resp = client.patch(
        f"/api/v1/admin/manager-employee-assignments/{mea.id}", json={"status": "REVOKED"}
    )
    assert resp.status_code == 200, resp.text


# --------------------------------------------------------------------------- #
# GET /manager-employee-assignments/{id}/effective-team                    #
# --------------------------------------------------------------------------- #


def test_effective_team_requires_a_relevant_permission(client_factory, seeded):
    assignment = _team_b_assignment(seeded)
    client = client_factory("no_relationship")
    resp = client.get(f"/api/v1/admin/manager-employee-assignments/{assignment.id}/effective-team")
    assert resp.status_code == 403


def test_effective_team_view_only_key_is_sufficient(client_factory, seeded):
    assignment = _team_b_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.view")
    client = client_factory("no_relationship")
    resp = client.get(f"/api/v1/admin/manager-employee-assignments/{assignment.id}/effective-team")
    assert resp.status_code == 200


def test_effective_team_exclusions_only_key_is_not_sufficient(client_factory, seeded):
    """manage_exclusions alone is NOT an accepted alternative on this GET
    route (approved plan's endpoint matrix)."""
    assignment = _team_b_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    client = client_factory("no_relationship")
    resp = client.get(f"/api/v1/admin/manager-employee-assignments/{assignment.id}/effective-team")
    assert resp.status_code == 403


# --------------------------------------------------------------------------- #
# POST .../hide and .../restore                                             #
# --------------------------------------------------------------------------- #


def test_hide_requires_manage_exclusions_not_assignments(client_factory, seeded):
    _make_b2_bamboo_derived(seeded)
    assignment = _team_b_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_assignments")
    client = client_factory("no_relationship")
    resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 403


def test_hide_with_manage_exclusions_key_succeeds(client_factory, seeded):
    _make_b2_bamboo_derived(seeded)
    assignment = _team_b_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    client = client_factory("no_relationship")
    resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 201, resp.text

    restore_resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/restore",
        json={"employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert restore_resp.status_code == 200, restore_resp.text


def test_hide_legacy_team_assignments_manage_still_works(client_factory, seeded):
    _make_b2_bamboo_derived(seeded)
    assignment = _team_b_assignment(seeded)
    _grant(seeded["db"], seeded["users"]["no_relationship"], "team_assignments.manage")
    client = client_factory("no_relationship")
    resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(seeded["employees"]["b2"].id)},
    )
    assert resp.status_code == 201, resp.text
