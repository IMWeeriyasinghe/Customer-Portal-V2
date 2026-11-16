"""
Fixture-based sync integration tests (FLOW.md §12 Gate 3 exit criterion:
"repeated fixture sync creates no duplicates; known assignment and leave
results reconcile") and FLOW.md §13 cases 14-15, now that the sync
pipeline exists (see tests/authorization/test_matrix.py's xfail notes,
which point here).

No live BambooHR/Graph dependency — every row here is a synthetic fixture
shaped like what app/integrations/bamboo/normalize.py would produce from a
real API response.
"""
from datetime import UTC, date, datetime

from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType
from app.models.sync import SyncRun
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, SyncInput, run_full_sync


def _sample_input() -> SyncInput:
    return SyncInput(
        leave_type_rows=[
            {"bamboo_type_id": "88", "name": "Leave", "units": "hours"},
            {"bamboo_type_id": "86", "name": "Time Off in Lieu (TOIL)", "units": "hours"},
        ],
        client_rows=[
            {"name": "Acme Corp", "source_key": "acme-corp"},
            {"name": "Beta Logistics", "source_key": "beta-logistics"},
        ],
        employee_rows=[
            {
                "bamboo_employee_id": "1001",
                "employee_number": "EN1001",
                "first_name": "Nadia",
                "last_name": "Silva",
                "display_name": "Nadia Silva",
                "status": "Active",
            },
            {
                "bamboo_employee_id": "1002",
                "employee_number": "EN1002",
                "first_name": "Tharindu",
                "last_name": "Perera",
                "display_name": "Tharindu Perera",
                "status": "Active",
            },
        ],
        assignment_rows=[
            {
                "employee_bamboo_id": "1001",
                "client_source_key": "acme-corp",
                "source_key": "clientdetail:1001:acme-corp",
                "start_date": date(2024, 1, 15),
            },
            {
                "employee_bamboo_id": "1002",
                "client_source_key": "beta-logistics",
                "source_key": "clientdetail:1002:beta-logistics",
                "start_date": date(2024, 2, 1),
            },
        ],
        leave_balance_rows=[
            {
                "employee_number": "EN1001",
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
                "bamboo_request_id": "req-1",
                "employee_bamboo_id": "1001",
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


def test_live_sync_creates_expected_records(db_session):
    result = run_full_sync(db_session, _sample_input(), mode=MODE_LIVE)

    assert result.status == "SUCCESS"
    assert db_session.query(Client).count() == 2
    assert db_session.query(Employee).count() == 2
    assert db_session.query(EmployeeClientAssignment).filter_by(status="CURRENT").count() == 2
    assert db_session.query(LeaveType).count() == 2
    assert db_session.query(LeaveBalanceSnapshot).count() == 1
    assert db_session.query(LeaveRequest).count() == 1
    assert db_session.query(SyncRun).filter_by(status="SUCCESS").count() == 1


# Case 14: repeated sync does not duplicate employee, assignment, leave, or client records.
def test_case_14_repeated_live_sync_is_idempotent(db_session):
    run_full_sync(db_session, _sample_input(), mode=MODE_LIVE)
    run_full_sync(db_session, _sample_input(), mode=MODE_LIVE)

    assert db_session.query(Client).count() == 2
    assert db_session.query(Employee).count() == 2
    assert db_session.query(EmployeeClientAssignment).count() == 2
    assert db_session.query(LeaveType).count() == 2
    assert db_session.query(LeaveBalanceSnapshot).count() == 1
    assert db_session.query(LeaveRequest).count() == 1


def test_live_sync_persists_bamboo_accrual_fields_and_resync_mirrors_source(db_session):
    """Backlog #2: accrual metrics persist verbatim; a same-day re-sync where
    BambooHR no longer supplies a metric clears it (None) rather than
    leaving a stale value presented as current."""
    sync_input = _sample_input()
    sync_input.leave_balance_rows[0].update(
        time_accrued=80.0,
        available_balance=60.5,
        time_scheduled=3.5,
        adjustments=-2.0,
        balance_effective_date=date(2026, 8, 1),
    )
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)
    snap = db_session.query(LeaveBalanceSnapshot).one()
    assert float(snap.time_accrued) == 80.0
    assert float(snap.available_balance) == 60.5
    assert float(snap.time_scheduled) == 3.5
    assert float(snap.adjustments) == -2.0
    assert snap.balance_effective_date == date(2026, 8, 1)

    run_full_sync(db_session, _sample_input(), mode=MODE_LIVE)
    db_session.expire_all()
    snap = db_session.query(LeaveBalanceSnapshot).one()
    assert float(snap.balance) == 64.0
    assert snap.time_accrued is None
    assert snap.available_balance is None
    assert snap.time_scheduled is None
    assert snap.adjustments is None
    assert snap.balance_effective_date is None


def test_dry_run_persists_nothing(db_session):
    result = run_full_sync(db_session, _sample_input(), mode=MODE_DRY_RUN)

    assert result.status == "SUCCESS"
    assert result.step_results["employees"]["created"] == 2
    assert db_session.query(Client).count() == 0
    assert db_session.query(Employee).count() == 0
    assert db_session.query(SyncRun).count() == 0


# Case 15: temporary upstream failure does not erase valid assignments or verified identities.
def test_case_15_fetch_failure_does_not_close_existing_assignment(db_session):
    run_full_sync(db_session, _sample_input(), mode=MODE_LIVE)

    # Second run: employee 1002's Client Details fetch failed this time
    # (simulated by an empty assignment_rows entry for them, marked as a
    # fetch failure) — their existing Beta Logistics assignment must
    # survive untouched, while an employee genuinely removed from every
    # client (1001, with zero rows and NOT marked as failed) has theirs
    # closed as a real signal.
    follow_up = _sample_input()
    follow_up.assignment_rows = []  # nobody's Client Details returned rows this run
    follow_up.fetch_failed_employee_bamboo_ids = {"1002"}  # but only 1002's fetch is known to have failed
    follow_up.leave_balance_rows = []
    follow_up.leave_request_rows = []

    run_full_sync(db_session, follow_up, mode=MODE_LIVE)

    emp_1001 = db_session.query(Employee).filter_by(bamboo_employee_id="1001").first()
    emp_1002 = db_session.query(Employee).filter_by(bamboo_employee_id="1002").first()

    assignment_1001 = (
        db_session.query(EmployeeClientAssignment).filter_by(employee_id=emp_1001.id).first()
    )
    assignment_1002 = (
        db_session.query(EmployeeClientAssignment).filter_by(employee_id=emp_1002.id).first()
    )

    assert assignment_1001.status == "CLOSED"  # genuine removal, correctly closed
    assert assignment_1002.status == "CURRENT"  # transient fetch failure, correctly preserved
