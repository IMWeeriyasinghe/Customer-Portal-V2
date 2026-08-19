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


def test_leave_balances_shows_only_the_latest_snapshot_per_type(client_factory, seeded):
    """A later-day re-sync creates a NEW snapshot row instead of updating the old one - only the newest shows."""
    from datetime import UTC, date, datetime

    from app.models import LeaveBalanceSnapshot, LeaveType

    db = seeded["db"]
    emp = seeded["employees"]["a1"]
    client_a = seeded["clients"]["a"]
    leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == "88").first()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp.id,
            client_id=client_a.id,
            leave_type_id=leave_type.id,
            as_of_date=date(2026, 9, 1),
            balance=99.0,
            used_year_to_date=1.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    client = client_factory("client_user_a")
    body = client.get(f"/api/v1/staff/{emp.id}/leave-balances").json()

    matching = [b for b in body if b["leave_type_name"] == "Leave"]
    assert len(matching) == 1
    assert matching[0]["balance"] == 99.0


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
