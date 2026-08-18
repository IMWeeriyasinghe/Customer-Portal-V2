"""
Gate 4 endpoint tests: dashboard announcements (portal-wide, not scope-
sensitive) and staff leave-balances/leave-requests (must enforce the exact
same scope as the staff detail endpoint — FLOW.md §13 case 12).
"""


def test_dashboard_requires_authentication_but_not_a_relationship(client_factory):
    client = client_factory("no_relationship")
    response = client.get("/api/v1/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert len(body["hero"]) == 1
    assert body["hero"][0]["title"] == "Welcome"
    assert len(body["news"]) == 1


def test_dashboard_requires_authentication(client_factory):
    client = client_factory(None)
    assert client.get("/api/v1/dashboard").status_code == 401


def test_leave_balances_visible_for_in_scope_employee(client_factory, seeded):
    client = client_factory("client_user_a")
    emp = seeded["employees"]["a1"]
    response = client.get(f"/api/v1/staff/{emp.id}/leave-balances")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["leave_type_name"] == "Leave"
    assert body[0]["balance"] == 40.0


def test_leave_requests_visible_for_in_scope_employee(client_factory, seeded):
    client = client_factory("client_user_a")
    emp = seeded["employees"]["a1"]
    response = client.get(f"/api/v1/staff/{emp.id}/leave-requests")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["bamboo_request_id"] == "req-a1-1"


def test_leave_endpoints_enforce_identical_scope_as_staff_detail(client_factory, seeded):
    """An out-of-scope employee's leave data is just as inaccessible as their profile (FLOW.md §13 case 12)."""
    client = client_factory("client_user_a")
    out_of_scope_employee = seeded["employees"]["c1"].id

    assert client.get(f"/api/v1/staff/{out_of_scope_employee}/leave-balances").status_code == 404
    assert client.get(f"/api/v1/staff/{out_of_scope_employee}/leave-requests").status_code == 404
