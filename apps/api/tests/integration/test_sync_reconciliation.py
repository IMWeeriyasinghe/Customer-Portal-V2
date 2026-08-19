"""
Active-only BambooHR reconciliation (UAT remediation, Gate 2 item 1.3):
an employee genuinely removed from BambooHR entirely (not just reported
Inactive/Terminated - that path is already covered by the normal
sync_employees_stage upsert) gets soft-deactivated, never hard-deleted,
and only when the run can positively confirm it saw a complete, sane
/employees response. See app/services/sync/stages.py
reconcile_missing_employees_stage.
"""
from datetime import UTC, date, datetime

from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, SyncInput, run_full_sync


def _employee_row(bamboo_id: str, name: str, status: str = "Active") -> dict:
    first, _, last = name.partition(" ")
    return {
        "bamboo_employee_id": bamboo_id,
        "first_name": first,
        "last_name": last,
        "display_name": name,
        "status": status,
    }


def _input_with_employees(employee_rows: list[dict], **overrides) -> SyncInput:
    defaults = dict(
        leave_type_rows=[{"bamboo_type_id": "88", "name": "Leave", "units": "hours"}],
        client_rows=[{"name": "Acme Corp", "source_key": "acme-corp"}],
        employee_rows=employee_rows,
        assignment_rows=[
            {
                "employee_bamboo_id": row["bamboo_employee_id"],
                "client_source_key": "acme-corp",
                "source_key": f"clientdetail:{row['bamboo_employee_id']}:acme-corp",
                "start_date": date(2024, 1, 15),
            }
            for row in employee_rows
        ],
        leave_balance_rows=[
            {
                "employee_bamboo_id": employee_rows[0]["bamboo_employee_id"],
                "client_source_key": "acme-corp",
                "bamboo_type_id": "88",
                "as_of_date": date(2026, 8, 18),
                "balance": 64.0,
                "used_year_to_date": 16.0,
                "units": "hours",
                "retrieved_at": datetime.now(UTC),
            }
        ],
        leave_request_rows=[
            {
                "bamboo_request_id": f"req-{employee_rows[0]['bamboo_employee_id']}",
                "employee_bamboo_id": employee_rows[0]["bamboo_employee_id"],
                "client_source_key": "acme-corp",
                "bamboo_type_id": "88",
                "status": "approved",
                "start_date": date(2026, 9, 1),
                "end_date": date(2026, 9, 3),
                "amount": 24.0,
                "units": "hours",
            }
        ],
        as_of=date(2026, 8, 18),
    )
    defaults.update(overrides)
    return SyncInput(**defaults)


def _four_employee_rows() -> list[dict]:
    return [
        _employee_row("1001", "Nadia Silva"),
        _employee_row("1002", "Tharindu Perera"),
        _employee_row("1003", "Priya Fernando"),
        _employee_row("1004", "Ruwan Jayasuriya"),
    ]


def test_employee_vanished_from_bamboo_is_soft_deactivated_not_deleted(db_session):
    run_full_sync(db_session, _input_with_employees(_four_employee_rows()), mode=MODE_LIVE)

    # Second run: employee 1004 no longer appears anywhere in the fetch at all.
    remaining = _four_employee_rows()[:3]
    result = run_full_sync(db_session, _input_with_employees(remaining), mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "applied"
    assert result.step_results["reconciliation"]["inactive_marked"] == 1

    vanished = db_session.query(Employee).filter_by(bamboo_employee_id="1004").first()
    assert vanished is not None, "row must be retained, never hard-deleted"
    assert vanished.status == "Inactive"

    assignment = db_session.query(EmployeeClientAssignment).filter_by(employee_id=vanished.id).first()
    assert assignment.status == "CLOSED"

    still_active = db_session.query(Employee).filter_by(bamboo_employee_id="1001").first()
    assert still_active.status == "Active"


def test_reconciliation_retains_leave_history_for_deactivated_employee(db_session):
    rows = [_employee_row("1001", "Nadia Silva"), _employee_row("1002", "Tharindu Perera")]
    run_full_sync(db_session, _input_with_employees(rows), mode=MODE_LIVE)

    # 1001 (the one with the leave balance/request fixture rows) vanishes next run.
    run_full_sync(db_session, _input_with_employees([rows[1]]), mode=MODE_LIVE)

    emp_1001 = db_session.query(Employee).filter_by(bamboo_employee_id="1001").first()
    assert emp_1001.status == "Inactive"
    assert db_session.query(LeaveBalanceSnapshot).filter_by(employee_id=emp_1001.id).count() == 1
    assert db_session.query(LeaveRequest).filter_by(employee_id=emp_1001.id).count() == 1


def test_reconciliation_skipped_on_partial_pagination(db_session):
    rows = _four_employee_rows()
    run_full_sync(db_session, _input_with_employees(rows), mode=MODE_LIVE)

    follow_up = _input_with_employees(rows[:1], pagination_confirmed=False)
    result = run_full_sync(db_session, follow_up, mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "skipped_partial_pagination"
    for row in rows:
        emp = db_session.query(Employee).filter_by(bamboo_employee_id=row["bamboo_employee_id"]).first()
        assert emp.status == "Active"


def test_reconciliation_skipped_on_empty_response(db_session):
    rows = _four_employee_rows()
    run_full_sync(db_session, _input_with_employees(rows), mode=MODE_LIVE)

    # An empty employee_rows list can't drive assignment/leave fixtures, so
    # build the follow-up input by hand rather than through the helper.
    from app.services.sync.orchestrator import SyncInput as _SI

    follow_up = _SI(employee_rows=[], as_of=date(2026, 8, 19))
    result = run_full_sync(db_session, follow_up, mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "skipped_guard_triggered"
    for row in rows:
        emp = db_session.query(Employee).filter_by(bamboo_employee_id=row["bamboo_employee_id"]).first()
        assert emp.status == "Active"


def test_reconciliation_guard_blocks_a_suspiciously_large_shrink(db_session):
    rows = _four_employee_rows()
    run_full_sync(db_session, _input_with_employees(rows), mode=MODE_LIVE)

    # Only 1 of 4 (75% would be deactivated) - over the 50% guard threshold.
    follow_up = _input_with_employees(rows[:1])
    result = run_full_sync(db_session, follow_up, mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "skipped_guard_triggered"
    for row in rows:
        emp = db_session.query(Employee).filter_by(bamboo_employee_id=row["bamboo_employee_id"]).first()
        assert emp.status == "Active"


def test_reconciliation_allows_a_small_genuine_attrition(db_session):
    rows = _four_employee_rows()
    run_full_sync(db_session, _input_with_employees(rows), mode=MODE_LIVE)

    # 1 of 4 (25%) vanishes - under the guard threshold, a real prune.
    follow_up = _input_with_employees(rows[:3])
    result = run_full_sync(db_session, follow_up, mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "applied"
    assert result.step_results["reconciliation"]["inactive_marked"] == 1
    vanished = db_session.query(Employee).filter_by(bamboo_employee_id="1004").first()
    assert vanished.status == "Inactive"


def test_reconciliation_skipped_and_not_persisted_on_dry_run(db_session):
    rows = _four_employee_rows()
    run_full_sync(db_session, _input_with_employees(rows), mode=MODE_LIVE)

    follow_up = _input_with_employees(rows[:3])
    result = run_full_sync(db_session, follow_up, mode=MODE_DRY_RUN)

    assert result.step_results["reconciliation"]["status"] == "skipped_dry_run"
    for row in rows:
        emp = db_session.query(Employee).filter_by(bamboo_employee_id=row["bamboo_employee_id"]).first()
        assert emp.status == "Active"
