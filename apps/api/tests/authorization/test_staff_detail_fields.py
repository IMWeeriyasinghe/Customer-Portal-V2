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
