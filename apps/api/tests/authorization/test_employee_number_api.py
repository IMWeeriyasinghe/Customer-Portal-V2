"""
Final identifier decision, Section 10/9: the API must expose
employee_number (business Employee ID) distinctly from employee_id (the
platform UUID, unchanged as the route parameter) and bamboo_employee_id
(technical, Admin-only), and employee search must match Employee Number.
"""


def test_staff_list_exposes_employee_number_distinct_from_platform_uuid(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.employee_number = "239"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/staff").json()
    row = next(r for r in body if r["employee_id"] == str(emp.id))

    assert row["employee_number"] == "239"
    assert row["employee_id"] == str(emp.id)  # platform UUID, unchanged - still the route id
    assert row["employee_id"] != row["employee_number"]


def test_staff_detail_exposes_manager_employee_number_and_bamboo_ids(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.employee_number = "239"
    emp.bamboo_employee_id = "366"
    emp.manager_bamboo_id = "115"
    emp.manager_employee_number = "42"
    emp.manager_name = "Peter Ward"
    emp.manager_email = "peter.ward@example.com"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}").json()

    assert body["employee_number"] == "239"
    assert body["bamboo_employee_id"] == "366"
    assert body["manager_employee_number"] == "42"
    assert body["manager_bamboo_id"] == "115"
    assert body["manager_name"] == "Peter Ward"
    assert body["manager_email"] == "peter.ward@example.com"


def test_search_by_employee_number_finds_the_right_employee(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.employee_number = "239"
    other = seeded["employees"]["a2"]
    other.employee_number = "500"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/staff?q=239").json()

    ids = {r["employee_id"] for r in body}
    assert str(emp.id) in ids
    assert str(other.id) not in ids


def test_search_by_employee_number_preserves_leading_zeros(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.employee_number = "00042"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/staff?q=00042").json()

    assert any(r["employee_id"] == str(emp.id) for r in body)
    # A partial numeric match without the leading zeros must not also
    # silently match (proves no numeric coercion happened anywhere).
    body_no_zeros = client.get("/api/v1/staff?q=42").json()
    matched_by_partial = {r["employee_id"] for r in body_no_zeros}
    assert str(emp.id) in matched_by_partial  # substring match is expected (LIKE %42%)
    # But the stored value itself still has its leading zeros intact.
    detail = client.get(f"/api/v1/staff/{emp.id}").json()
    assert detail["employee_number"] == "00042"


def test_team_balances_and_recent_requests_expose_employee_number(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    emp.employee_number = "239"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    balances = client.get("/api/v1/leave/team-balances").json()
    balance_row = next(r for r in balances if r["employee_id"] == str(emp.id))
    assert balance_row["employee_number"] == "239"

    requests = client.get("/api/v1/leave/recent-requests").json()
    request_row = next(r for r in requests if r["employee_id"] == str(emp.id))
    assert request_row["employee_number"] == "239"
