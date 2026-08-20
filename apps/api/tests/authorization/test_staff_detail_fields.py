"""Assigned Team parity fields: mobile_phone, date_of_birth, has_photo, business_partner_name."""
from datetime import date

from app.repositories.employee_bp_assignments import grant_bp_assignment


def test_list_includes_phone_dob_and_has_photo_flag(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.mobile_phone = "+94 71 234 5678"
    emp.date_of_birth = date(1990, 5, 1)
    emp.photo_url = "https://bamboo.example/photo.jpg"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/staff").json()
    row = next(r for r in body if r["employee_id"] == str(emp.id))

    assert row["mobile_phone"] == "+94 71 234 5678"
    assert row["date_of_birth"] == "1990-05-01"
    assert row["has_photo"] is True
    # The raw BambooHR URL must never appear anywhere in the API response.
    assert "bamboo.example" not in client.get("/api/v1/staff").text


def test_detail_includes_hire_date_and_business_partner(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.hire_date = date(2022, 1, 10)
    seeded["db"].commit()

    bp_user = seeded["users"]["diji_bp"]
    grant_bp_assignment(seeded["db"], user_id=bp_user.id, employee_id=emp.id)

    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert body["hire_date"] == "2022-01-10"
    assert body["business_partner_name"] == bp_user.display_name


def test_detail_business_partner_is_none_when_unassigned(client_factory, seeded):
    # a1 already has a seeded BP assignment (conftest) - a2 does not.
    emp = seeded["employees"]["a2"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()
    assert body["business_partner_name"] is None
    assert body["business_partner_email"] is None


def test_detail_includes_business_partner_email(client_factory, seeded):
    bp_user = seeded["users"]["diji_bp"]
    emp = seeded["employees"]["a1"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()
    assert body["business_partner_email"] == bp_user.email


def test_detail_includes_client_wide_manager(client_factory, seeded):
    # emp_a1 is at client_a, where manager_wide_a is a CLIENT_WIDE Client
    # Manager (conftest) - every employee at that client is covered.
    emp = seeded["employees"]["a1"]
    manager = seeded["users"]["manager_wide_a"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert len(body["client_managers"]) == 1
    entry = body["client_managers"][0]
    assert entry["email"] == manager.email
    assert entry["scope"] == "CLIENT_WIDE"
    assert entry["client_name"] == "Acme Corp"


def test_detail_team_scoped_manager_applies_only_to_named_team_member(client_factory, seeded):
    # manager_team_b is TEAM_SCOPED at client_b with only emp_b1 on their
    # team (conftest's ManagerEmployeeAssignment) - emp_b2 is at the same
    # client but must NOT show this manager. Viewed as admin (who can see
    # both) so the difference isn't confused with a scope-visibility 404.
    manager = seeded["users"]["manager_team_b"]
    emp_on_team = seeded["employees"]["b1"]
    emp_not_on_team = seeded["employees"]["b2"]
    client = client_factory("admin")

    body_on_team = client.get(f"/api/v1/staff/{emp_on_team.id}").json()
    assert len(body_on_team["client_managers"]) == 1
    assert body_on_team["client_managers"][0]["email"] == manager.email
    assert body_on_team["client_managers"][0]["scope"] == "TEAM_SCOPED"

    body_not_on_team = client.get(f"/api/v1/staff/{emp_not_on_team.id}").json()
    assert body_not_on_team["client_managers"] == []


def test_detail_client_managers_empty_when_none_assigned(client_factory, seeded):
    # emp_c1 is at client_c, which has no Client Manager relationship at all.
    emp = seeded["employees"]["c1"]
    client = client_factory("admin")
    body = client.get(f"/api/v1/staff/{emp.id}").json()
    assert body["client_managers"] == []


def test_detail_client_manager_never_includes_out_of_scope_client(client_factory, seeded):
    # A caller scoped only to client_a must never see a Client Manager
    # relationship that lives on a client outside their own scope, even
    # via an employee id they happen to know.
    emp_b1 = seeded["employees"]["b1"]
    client = client_factory("client_user_a")
    resp = client.get(f"/api/v1/staff/{emp_b1.id}")
    assert resp.status_code == 404
