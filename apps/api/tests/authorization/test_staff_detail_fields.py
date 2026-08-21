"""
Assigned Team parity fields: mobile_phone, date_of_birth, has_photo,
Business Partner (Reports-To manager_name/manager_email presentation),
and Client Managers (client-scoped, from the client_managers table).
"""
from datetime import date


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
    # emp_a1's manager_name/manager_email (Reports-To fields) are seeded
    # in conftest - these ARE the "Business Partner" presentation now,
    # not a separate EmployeeBPAssignment relationship.
    emp = seeded["employees"]["a1"]
    emp.hire_date = date(2022, 1, 10)
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert body["hire_date"] == "2022-01-10"
    assert body["manager_name"] == "Business Partner Name"
    assert body["manager_email"] == "bp.manager@example.com"


def test_detail_business_partner_is_empty_when_unassigned(client_factory, seeded):
    # a1 has manager_name/manager_email seeded (conftest) - a2 does not,
    # so it falls back to the schema's empty-string default, never null
    # or a fabricated value.
    emp = seeded["employees"]["a2"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()
    assert body["manager_name"] == ""
    assert body["manager_email"] == ""


def test_detail_never_exposes_business_partner_phone_or_technical_ids(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()
    assert "business_partner_phone" not in body
    assert "manager_phone" not in body


def test_detail_includes_client_managers_for_the_selected_client(client_factory, seeded):
    # emp_a1 is at client_a, which has one active Client Manager row
    # (conftest's client_manager_a) in the client_managers table.
    emp = seeded["employees"]["a1"]
    manager = seeded["client_managers"]["a"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert len(body["client_managers"]) == 1
    entry = body["client_managers"][0]
    assert entry["id"] == str(manager.id)
    assert entry["name"] == "Acme Client Manager"
    assert entry["email"] == "cm.acme@example.com"
    assert entry["phone"] == "+94 71 000 0000"


def test_detail_client_managers_empty_when_none_assigned(client_factory, seeded):
    # emp_c1 is at client_c, which has no Client Manager rows at all.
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
