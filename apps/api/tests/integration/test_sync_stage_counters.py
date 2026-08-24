"""
Additional sync-summary counters added to SyncRun.step_results (no schema
change - step_results is already flexible JSON): sync_employees_stage's
future_starters/missing_employee_number/manager_number_unresolved, and
sync_leave_requests_stage's unresolved_bamboo_id breakdown of its existing
skipped counter. See tests/integration/test_sync.py and
tests/integration/test_future_starters.py for the fixture conventions
these tests follow.
"""
from datetime import date

from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync

AS_OF = date(2026, 8, 24)


def test_sync_employees_stage_counts_future_starters_and_missing_employee_number(db_session):
    sync_input = SyncInput(
        employee_rows=[
            {
                "bamboo_employee_id": "1",
                "employee_number": "EN1",
                "display_name": "Active With Number",
                "status": "Active",
            },
            {
                "bamboo_employee_id": "2",
                # employee_number deliberately omitted - blank/missing.
                "display_name": "Active Without Number",
                "status": "Active",
            },
            {
                "bamboo_employee_id": "3",
                "employee_number": "EN3",
                "display_name": "Future Starter",
                "status": "Inactive",
                "employment_lifecycle_state": "FUTURE_STARTER",
                "hire_date": date(2026, 9, 15),
            },
        ],
        as_of=AS_OF,
    )

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employees = result.step_results["employees"]
    assert employees["created"] == 3
    assert employees["future_starters"] == 1
    assert employees["missing_employee_number"] == 1


def test_sync_employees_stage_counts_manager_number_unresolved(db_session):
    sync_input = SyncInput(
        employee_rows=[
            {
                "bamboo_employee_id": "1",
                "employee_number": "EN1",
                "display_name": "Has Resolvable Manager",
                "status": "Active",
                "manager_employee_number": "EN2",
            },
            {
                "bamboo_employee_id": "2",
                "employee_number": "EN2",
                "display_name": "The Manager",
                "status": "Active",
            },
            {
                "bamboo_employee_id": "3",
                "employee_number": "EN3",
                "display_name": "Has Unresolvable Manager",
                "status": "Active",
                "manager_employee_number": "EN-DOES-NOT-EXIST",
            },
        ],
        as_of=AS_OF,
    )

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employees = result.step_results["employees"]
    assert employees["manager_number_unresolved"] == 1


def test_sync_leave_requests_stage_splits_unresolved_bamboo_id_from_skipped(db_session):
    sync_input = SyncInput(
        leave_type_rows=[{"bamboo_type_id": "88", "name": "Leave", "units": "hours"}],
        employee_rows=[
            {
                "bamboo_employee_id": "1",
                "employee_number": "EN1",
                "display_name": "Known Employee",
                "status": "Active",
            },
        ],
        leave_request_rows=[
            {
                # Unknown bamboo_employee_id - employee lookup fails.
                "bamboo_request_id": "req-unresolved-employee",
                "employee_bamboo_id": "does-not-exist",
                "bamboo_type_id": "88",
                "status": "approved",
                "start_date": date(2026, 8, 1),
                "end_date": date(2026, 8, 2),
                "amount": 8.0,
                "units": "hours",
            },
            {
                # Known employee, unknown leave type - employee lookup
                # succeeds but leave_type lookup fails.
                "bamboo_request_id": "req-unresolved-type",
                "employee_bamboo_id": "1",
                "bamboo_type_id": "does-not-exist",
                "status": "approved",
                "start_date": date(2026, 8, 3),
                "end_date": date(2026, 8, 4),
                "amount": 8.0,
                "units": "hours",
            },
            {
                "bamboo_request_id": "req-ok",
                "employee_bamboo_id": "1",
                "bamboo_type_id": "88",
                "status": "approved",
                "start_date": date(2026, 8, 5),
                "end_date": date(2026, 8, 6),
                "amount": 8.0,
                "units": "hours",
            },
        ],
        as_of=AS_OF,
    )

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    leave_requests = result.step_results["leave_requests"]
    assert leave_requests["created"] == 1
    assert leave_requests["skipped"] == 2
    assert leave_requests["unresolved_bamboo_id"] == 1
