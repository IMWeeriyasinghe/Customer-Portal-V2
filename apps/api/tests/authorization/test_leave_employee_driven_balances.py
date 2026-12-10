"""
Leave Management Dashboard Team Balances - employee-driven inclusion
(v2.12.1). Confirms an in-scope ACTIVE employee always gets exactly one
row, even with zero LeaveBalanceSnapshot rows - the real-world shape
discovered live in Dev for two multi-current-client employees (both with a
blank Employee Number, so BambooHR's Employee-Number-keyed "Portal Leave
Balance Sync" report could never resolve them, even though they have real
LeaveRequest history and are correctly in scope). Before this fix,
list_current_team_balances() INNER JOINed from LeaveBalanceSnapshot, so an
otherwise-visible employee with no snapshot simply never appeared.
"""
from datetime import UTC, date, datetime, timedelta

from app.models import (
    Employee,
    EmployeeClientAssignment,
    LeaveRequest,
    LeaveType,
    ManagerEmployeeAssignment,
    UserClientAssignment,
)

# A leave request start date that stays inside the default 90-day recent-requests window.
_recent = datetime.now(UTC).date() - timedelta(days=10)


def _leave_type(db):
    return db.query(LeaveType).filter(LeaveType.bamboo_type_id == "88").first()


def test_in_scope_employee_with_no_snapshot_still_appears(client_factory, seeded):
    """Scenario: in-scope employee + no LeaveBalanceSnapshot -> one row, balances empty, never fabricated zero."""
    db = seeded["db"]
    emp = Employee(bamboo_employee_id="950", first_name="No", last_name="Balance", display_name="No Balance")
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id, client_id=seeded["clients"]["a"].id, source_key="no-bal-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.commit()

    client = client_factory("admin")
    body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in body if r["employee_id"] == str(emp.id))
    assert row["balances"] == []


def test_employee_with_leave_requests_but_no_snapshot_appears_in_both_endpoints(client_factory, seeded):
    """Scenario: LeaveRequest exists, LeaveBalanceSnapshot does not - must appear in
    team-balances (with empty balances) AND in recent-requests (mirrors
    Annalize Dabara's real shape: 13 LeaveRequest rows, 0 snapshot rows)."""
    db = seeded["db"]
    emp = Employee(bamboo_employee_id="951", first_name="Req", last_name="Only", display_name="Req Only")
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id, client_id=seeded["clients"]["a"].id, source_key="req-only-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.add(
        LeaveRequest(
            employee_id=emp.id, client_id=seeded["clients"]["a"].id, leave_type_id=_leave_type(db).id,
            bamboo_request_id="req-only-1", status="approved",
            start_date=_recent, end_date=_recent + timedelta(days=1), amount=8.0, units="hours",
        )
    )
    db.commit()

    client = client_factory("admin")
    balances_body = client.get("/api/v1/leave/team-balances").json()
    balances_row = next(r for r in balances_body if r["employee_id"] == str(emp.id))
    assert balances_row["balances"] == []

    requests_body = client.get("/api/v1/leave/recent-requests").json()
    assert any(r["bamboo_request_id"] == "req-only-1" for r in requests_body)


def test_multi_client_employee_with_no_snapshot_is_exactly_one_row(client_factory, seeded):
    """Scenario: multi-client (2 CURRENT assignments) + no snapshot -> still exactly
    ONE row (never duplicated per client), clients[] shows both, balances empty."""
    db = seeded["db"]
    emp = Employee(
        bamboo_employee_id="952", first_name="Multi", last_name="NoBalance", display_name="Multi NoBalance",
    )
    db.add(emp)
    db.flush()
    db.add_all(
        [
            EmployeeClientAssignment(
                employee_id=emp.id, client_id=seeded["clients"]["a"].id, source_key="multi-nb-a",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp.id, client_id=seeded["clients"]["b"].id, source_key="multi-nb-b",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
        ]
    )
    db.commit()

    client = client_factory("admin")
    body = client.get("/api/v1/leave/team-balances").json()
    rows = [r for r in body if r["employee_id"] == str(emp.id)]
    assert len(rows) == 1
    row = rows[0]
    assert row["balances"] == []
    names = {c["name"] for c in row["clients"]}
    assert names == {"Acme Corp", "Beta Logistics"}
    assert row["client_id"] is None  # ambiguous for >1 current client, never first-wins


def test_team_scoped_client_manager_sees_their_no_snapshot_team_member(client_factory, seeded):
    """The Jeremy Gumley shape: a TEAM_SCOPED Client Manager's Assigned Team
    includes a multi-client, no-snapshot employee - Leave must show them too."""
    db = seeded["db"]
    client_b = seeded["clients"]["b"]
    emp_b2 = seeded["employees"]["b2"]  # has a CURRENT assignment to client_b, no snapshot seeded

    team_assignment = (
        db.query(UserClientAssignment)
        .filter(
            UserClientAssignment.user_id == seeded["users"]["manager_team_b"].id,
            UserClientAssignment.client_id == client_b.id,
        )
        .first()
    )
    # emp_b2 is deliberately NOT on manager_team_b's team in the base fixture
    # (only emp_b1 is) - add it here so this manager's team includes a
    # second, no-snapshot employee alongside emp_b1.
    db.add(ManagerEmployeeAssignment(user_client_assignment_id=team_assignment.id, employee_id=emp_b2.id))
    db.commit()

    client = client_factory("manager_team_b")
    body = client.get("/api/v1/leave/team-balances").json()
    ids = {r["employee_id"] for r in body}
    assert str(emp_b2.id) in ids
    row = next(r for r in body if r["employee_id"] == str(emp_b2.id))
    assert row["balances"] == []


def test_portal_admin_sees_the_no_snapshot_employee_too(client_factory, seeded):
    db = seeded["db"]
    emp = Employee(bamboo_employee_id="953", first_name="Admin", last_name="Visible", display_name="Admin Visible")
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id, client_id=seeded["clients"]["c"].id, source_key="admin-vis-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.commit()

    client = client_factory("admin")
    body = client.get("/api/v1/leave/team-balances").json()
    assert any(r["employee_id"] == str(emp.id) for r in body)


def test_out_of_scope_employee_still_excluded_even_with_no_snapshot(client_factory, seeded):
    """The employee-driven rewrite must not widen scope - an employee outside
    the caller's visible_employee_ids stays invisible, snapshot or not."""
    db = seeded["db"]
    emp = Employee(bamboo_employee_id="954", first_name="Out", last_name="OfScope", display_name="Out OfScope")
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id, client_id=seeded["clients"]["c"].id, source_key="oos-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.commit()

    client = client_factory("client_user_a")  # scoped to client_a only
    body = client.get("/api/v1/leave/team-balances").json()
    assert all(r["employee_id"] != str(emp.id) for r in body)


def test_no_leave_balance_available_is_never_a_zero_balance_entry(client_factory, seeded):
    """balances == [] (no entry at all) must never be confused with a real
    leave-type entry whose balance happens to be 0 - the two are
    structurally distinct in the response, not just a display nuance."""
    db = seeded["db"]
    emp = Employee(bamboo_employee_id="955", first_name="Zero", last_name="VsNone", display_name="Zero VsNone")
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id, client_id=seeded["clients"]["a"].id, source_key="zero-vs-none-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.commit()

    client = client_factory("admin")
    body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in body if r["employee_id"] == str(emp.id))
    assert row["balances"] == []
    assert len(row["balances"]) == 0


def test_active_team_member_count_includes_no_snapshot_employees(client_factory, seeded):
    """Scoped employee population, not snapshot population - matches the
    live Jeremy Gumley symptom ('1 Active team member' instead of 3)."""
    db = seeded["db"]
    client_c = seeded["clients"]["c"]
    emp_extra = Employee(
        bamboo_employee_id="956", first_name="Extra", last_name="Scoped", display_name="Extra Scoped",
    )
    db.add(emp_extra)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp_extra.id, client_id=client_c.id, source_key="extra-scoped-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.commit()

    client = client_factory("admin")
    body = client.get("/api/v1/leave/team-balances").json()
    ids = {r["employee_id"] for r in body}
    # emp_c1 (seeded, has a balance) and emp_extra (no balance) both count.
    assert str(seeded["employees"]["c1"].id) in ids
    assert str(emp_extra.id) in ids
