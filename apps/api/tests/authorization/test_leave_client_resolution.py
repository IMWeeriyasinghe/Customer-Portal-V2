"""
Leave Management Dashboard client resolution - verifies Team Balances and
Recent Requests resolve each employee's displayed Client the same way
Assigned Team does (via CURRENT EmployeeClientAssignment), not via the
denormalized, independently-resolved LeaveBalanceSnapshot/LeaveRequest
client_id column, which can go stale/null after a transient BambooHR
"Client Details" fetch failure during sync (the root cause of the blank-
Client investigation this fix addresses).
"""
from datetime import UTC, date, datetime

from app.models import Client, Employee, EmployeeClientAssignment, LeaveBalanceSnapshot, LeaveRequest, LeaveType


def _leave_type(db):
    return db.query(LeaveType).filter(LeaveType.bamboo_type_id == "88").first()


def test_employee_with_one_current_client_shows_it(client_factory, seeded):
    """Scenario 1: one current client resolves cleanly, matching Assigned Team."""
    client = client_factory("admin")
    row = next(
        r for r in client.get("/api/v1/leave/team-balances").json()
        if r["employee_id"] == str(seeded["employees"]["a1"].id)
    )
    assert [c["name"] for c in row["clients"]] == ["Acme Corp"]
    assert row["client_name"] == "Acme Corp"
    assert row["client_id"] == str(seeded["clients"]["a"].id)


def test_employee_with_multiple_current_clients_shows_both_as_one_row(client_factory, seeded):
    """Scenarios 2 + 10: two CURRENT assignments -> one balance row, both
    client names comma-joined, clients[] carries both, balance NOT doubled."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    client_b = seeded["clients"]["b"]
    db.add(
        EmployeeClientAssignment(
            employee_id=emp_a1.id, client_id=client_b.id, source_key="multi-k",
            status="CURRENT", start_date=date(2025, 1, 1),
        )
    )
    db.commit()

    client = client_factory("admin")
    body = client.get("/api/v1/leave/team-balances").json()
    rows = [r for r in body if r["employee_id"] == str(emp_a1.id)]

    assert len(rows) == 1, "must stay one row per employee, never one per client"
    row = rows[0]
    names = {c["name"] for c in row["clients"]}
    assert names == {"Acme Corp", "Beta Logistics"}
    assert row["client_name"] in ("Acme Corp, Beta Logistics", "Beta Logistics, Acme Corp")
    assert row["client_id"] is None, "ambiguous for >1 current client - never first-wins"
    # original seeded balance (40.0) must appear exactly once, not duplicated per client.
    leave_balances = [b for b in row["balances"] if b["leave_type_name"] == "Leave"]
    assert len(leave_balances) == 1
    assert leave_balances[0]["balance"] == 40.0


def test_employee_with_no_current_client_gets_empty_clients(client_factory, seeded):
    """Scenario 3: a balance exists but the employee has no CURRENT
    assignment at all (e.g. future starter / data anomaly) - never a guess."""
    db = seeded["db"]
    orphan = Employee(
        bamboo_employee_id="900", first_name="Orphan", last_name="Employee", display_name="Orphan Employee",
    )
    db.add(orphan)
    db.flush()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=orphan.id,
            client_id=None,
            leave_type_id=_leave_type(db).id,
            as_of_date=date(2026, 8, 18),
            balance=5.0,
            used_year_to_date=0.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    client = client_factory("admin")
    row = next(r for r in client.get("/api/v1/leave/team-balances").json() if r["employee_id"] == str(orphan.id))
    assert row["clients"] == []
    assert row["client_name"] is None
    assert row["client_id"] is None


def test_employee_with_only_a_closed_historical_assignment_has_no_current_client(client_factory, seeded):
    """Scenario 4: a CLOSED-only assignment must not surface as a current client."""
    db = seeded["db"]
    emp = Employee(
        bamboo_employee_id="901", first_name="Former", last_name="Contractor", display_name="Former Contractor",
    )
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id,
            client_id=seeded["clients"]["a"].id,
            source_key="closed-k",
            status="CLOSED",
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31),
        )
    )
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp.id,
            client_id=seeded["clients"]["a"].id,
            leave_type_id=_leave_type(db).id,
            as_of_date=date(2026, 8, 18),
            balance=3.0,
            used_year_to_date=0.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    client = client_factory("admin")
    row = next(r for r in client.get("/api/v1/leave/team-balances").json() if r["employee_id"] == str(emp.id))
    assert row["clients"] == []
    assert row["client_name"] is None


def test_internal_bench_employee_classification_reflected(client_factory, seeded):
    """Scenario 5: a Dijital Team / internal-bench employee's client resolves
    with is_internal_bench/classification carried through from the client row."""
    db = seeded["db"]
    bench_client = Client(
        name="Dijital Team", name_normalized="dijitalteam", source_key="bench-1",
        is_internal_bench=True, classification="internal_bench",
    )
    db.add(bench_client)
    db.flush()
    emp = Employee(bamboo_employee_id="902", first_name="Bench", last_name="Person", display_name="Bench Person")
    db.add(emp)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=emp.id, client_id=bench_client.id, source_key="bench-k",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp.id, client_id=bench_client.id, leave_type_id=_leave_type(db).id,
            as_of_date=date(2026, 8, 18), balance=12.0, used_year_to_date=0.0, units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    client = client_factory("admin")
    row = next(r for r in client.get("/api/v1/leave/team-balances").json() if r["employee_id"] == str(emp.id))
    assert row["client_name"] == "Dijital Team"
    assert row["is_internal_bench"] is True
    assert row["classification"] == "internal_bench"


def test_snapshot_with_null_client_id_still_resolves_via_current_assignment(client_factory, seeded):
    """Scenario 6: the exact root-cause shape - LeaveBalanceSnapshot.client_id
    is NULL (as happens after a transient BambooHR fetch failure) but a
    CURRENT EmployeeClientAssignment exists. Must still resolve to Acme Corp."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    snapshot = (
        db.query(LeaveBalanceSnapshot)
        .filter(LeaveBalanceSnapshot.employee_id == emp_a1.id)
        .first()
    )
    snapshot.client_id = None
    db.commit()

    client = client_factory("admin")
    row = next(r for r in client.get("/api/v1/leave/team-balances").json() if r["employee_id"] == str(emp_a1.id))
    assert row["client_name"] == "Acme Corp"
    assert row["clients"][0]["name"] == "Acme Corp"


def test_snapshot_client_differs_from_current_assignment_authoritative_wins(client_factory, seeded):
    """Scenario 7: the snapshot's own (denormalized) client_id disagrees with
    the CURRENT assignment - the CURRENT assignment must win, never the stale
    snapshot value."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    client_c = seeded["clients"]["c"]
    snapshot = (
        db.query(LeaveBalanceSnapshot)
        .filter(LeaveBalanceSnapshot.employee_id == emp_a1.id)
        .first()
    )
    snapshot.client_id = client_c.id  # stale/wrong denormalized value
    db.commit()

    client = client_factory("admin")
    row = next(r for r in client.get("/api/v1/leave/team-balances").json() if r["employee_id"] == str(emp_a1.id))
    assert row["client_name"] == "Acme Corp"
    assert "Cascade Retail" not in row["client_name"]


def test_recent_requests_resolves_client_via_current_assignment_not_request_client_id(client_factory, seeded):
    """Same root-cause shape as scenario 6/7, exercised through recent-requests
    rather than team-balances."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    req = db.query(LeaveRequest).filter(LeaveRequest.employee_id == emp_a1.id).first()
    req.client_id = None
    db.commit()

    client = client_factory("admin")
    requests_body = client.get("/api/v1/leave/recent-requests").json()
    row = next(r for r in requests_body if r["bamboo_request_id"] == "req-a1-1")
    assert row["client_name"] == "Acme Corp"
    assert row["clients"][0]["name"] == "Acme Corp"


def test_recent_requests_multi_client_employee_one_row_both_clients(client_factory, seeded):
    """Multi-client handling mirrored on the requests endpoint."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    client_b = seeded["clients"]["b"]
    db.add(
        EmployeeClientAssignment(
            employee_id=emp_a1.id, client_id=client_b.id, source_key="multi-k2",
            status="CURRENT", start_date=date(2025, 1, 1),
        )
    )
    db.commit()

    client = client_factory("admin")
    requests_body = client.get("/api/v1/leave/recent-requests").json()
    rows = [r for r in requests_body if r["bamboo_request_id"] == "req-a1-1"]
    assert len(rows) == 1
    names = {c["name"] for c in rows[0]["clients"]}
    assert names == {"Acme Corp", "Beta Logistics"}
    assert rows[0]["client_id"] is None
