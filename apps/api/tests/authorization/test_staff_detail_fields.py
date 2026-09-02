"""
Assigned Team parity fields: mobile_phone, date_of_birth, has_photo,
Business Partner (Reports-To manager_name/manager_email presentation),
and Client Managers (per-employee: only the manager(s) linked to THIS
employee's CURRENT assignment at the selected client, via the
employee_client_assignment_managers junction - never the client-wide list).
"""
from datetime import UTC, date, datetime

from app.models.client_manager import EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment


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


def test_detail_includes_client_managers_linked_to_this_employee(client_factory, seeded):
    # emp_a1's own client_a assignment is junction-linked to exactly one
    # manager (client_manager_detail_a) - conftest.
    emp = seeded["employees"]["a1"]
    manager = seeded["client_managers"]["detail_a"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert len(body["client_managers"]) == 1
    entry = body["client_managers"][0]
    assert entry["id"] == str(manager.id)
    assert entry["name"] == "Detail Panel Manager A"
    assert entry["email"] == "cm.detail.a@example.com"
    assert entry["phone"] == "+94 71 000 0010"


def test_detail_client_managers_exclude_a_same_client_manager_not_linked_to_the_employee(
    client_factory, seeded
):
    # client_manager_a is an ACTIVE manager of client_a but is linked to
    # neither emp_a1 nor emp_a2. It must never appear in their panels - the
    # old client-wide lookup would have shown it.
    emp = seeded["employees"]["a1"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    emails = {m["email"] for m in body["client_managers"]}
    assert "cm.acme@example.com" not in emails
    assert emails == {"cm.detail.a@example.com"}


def test_detail_client_managers_returns_all_linked_when_multiple(client_factory, seeded):
    # emp_a2's client_a assignment is junction-linked to two managers.
    emp = seeded["employees"]["a2"]
    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    got = [(m["name"], m["email"]) for m in body["client_managers"]]
    assert got == [
        ("Detail Panel Manager A", "cm.detail.a@example.com"),
        ("Detail Panel Manager B", "cm.detail.b@example.com"),
    ]


def test_detail_client_managers_visible_to_portal_admin_via_junction(client_factory, seeded):
    # Portal Admin path is unchanged - still resolves the same per-employee
    # junction list, not a global one.
    emp = seeded["employees"]["a2"]
    client = client_factory("admin")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert {m["email"] for m in body["client_managers"]} == {
        "cm.detail.a@example.com",
        "cm.detail.b@example.com",
    }


def test_detail_client_managers_deduped_across_doubled_current_assignment(client_factory, seeded):
    # Transient pre-dedup state: a second CURRENT assignment for the same
    # (employee, client) with its own junction to a manager emp_a1 is
    # already linked to. The manager must still be returned exactly once.
    db = seeded["db"]
    emp = seeded["employees"]["a1"]
    client_a = seeded["clients"]["a"]
    manager = seeded["client_managers"]["detail_a"]
    now = datetime.now(UTC)

    dup = EmployeeClientAssignment(
        employee_id=emp.id,
        client_id=client_a.id,
        source_key="k1-dup",
        status="CURRENT",
        start_date=date(2024, 1, 1),
    )
    db.add(dup)
    db.flush()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=dup.id,
            client_manager_id=manager.id,
            source="BAMBOO_HR",
            source_key=f"{dup.id}:{manager.id}",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.commit()

    body = client_factory("client_user_a").get(f"/api/v1/staff/{emp.id}").json()
    assert [m["email"] for m in body["client_managers"]] == ["cm.detail.a@example.com"]


def test_detail_client_managers_empty_when_none_assigned(client_factory, seeded):
    # emp_c1 is at client_c and has no junction rows at all.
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
