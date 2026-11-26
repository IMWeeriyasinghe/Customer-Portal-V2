"""
Active-only BambooHR reconciliation (UAT remediation, Gate 2 item 1.3;
corrected by the "Active-Employees-Only Platform Database" requirement,
which supersedes the original "retain inactive employees for history"
assumption - see docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md).

An employee genuinely removed from BambooHR entirely (not just reported
Inactive/Terminated - that path is already covered by the normal
sync_employees_stage upsert) is first soft-deactivated by
reconcile_missing_employees_stage (app/services/sync/stages.py) - this
happens only when the run can positively confirm it saw a complete,
sane /employees response. Soft-deactivation alone is NOT the final
state: the very same LIVE sync run then physically purges every
confirmed-inactive employee (app/services/employee_cleanup.py) via
purge_confirmed_inactive_employees_stage, provided the run supplied a
resolvable actor_user_id (AuditEvent.actor_user_id is a mandatory FK).
A run with no actor is a deliberate degenerate/fallback case (see
test_reconciliation_without_an_actor_marks_inactive_but_does_not_purge)
- not the target "complete and successful" state, which always has an
actor (the admin who triggered it, or the resolved system actor the
maintenance script requires - see scripts/live_bamboo_sync.py).
"""
from datetime import UTC, date, datetime

from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest
from app.models.user import User
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, SyncInput, run_full_sync


def _make_admin(db) -> User:
    user = User(email="admin@example.com", email_normalized="admin@example.com", is_portal_admin=True)
    db.add(user)
    db.flush()
    return user


def _employee_row(bamboo_id: str, name: str, status: str = "Active") -> dict:
    first, _, last = name.partition(" ")
    return {
        "bamboo_employee_id": bamboo_id,
        "employee_number": f"EN{bamboo_id}",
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
                "employee_number": employee_rows[0]["employee_number"],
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


def test_employee_vanished_from_bamboo_is_soft_deactivated_then_purged_in_the_same_run(db_session):
    admin = _make_admin(db_session)
    run_full_sync(
        db_session, _input_with_employees(_four_employee_rows(), actor_user_id=admin.id), mode=MODE_LIVE
    )

    # Second run: employee 1004 no longer appears anywhere in the fetch at all.
    remaining = _four_employee_rows()[:3]
    result = run_full_sync(
        db_session, _input_with_employees(remaining, actor_user_id=admin.id), mode=MODE_LIVE
    )

    assert result.step_results["reconciliation"]["status"] == "applied"
    assert result.step_results["reconciliation"]["inactive_marked"] == 1
    assert result.step_results["purge"]["status"] == "applied"
    assert result.step_results["purge"]["purged"] == 1

    # The row is physically gone by the end of THIS SAME successful run -
    # BambooHR remains the source of history, the portal only keeps the
    # active operational roster (see docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md).
    vanished = db_session.query(Employee).filter_by(bamboo_employee_id="1004").first()
    assert vanished is None, "row must be physically removed, never retained"

    still_active = db_session.query(Employee).filter_by(bamboo_employee_id="1001").first()
    assert still_active.status == "Active"

    # No orphaned assignment row left dangling for the purged employee.
    remaining_employee_ids = {e.id for e in db_session.query(Employee).all()}
    for assignment in db_session.query(EmployeeClientAssignment).all():
        assert assignment.employee_id in remaining_employee_ids


def test_reconciliation_without_an_actor_marks_inactive_but_does_not_purge(db_session):
    """
    Degenerate/fallback case: a run with no resolvable actor (no admin
    HTTP caller, no maintenance-script actor resolved) still soft-
    deactivates safely, but purge_confirmed_inactive_employees_stage has
    a mandatory AuditEvent.actor_user_id FK and skips rather than
    guessing an actor. This is NOT the target "complete and successful"
    end state - see scripts/live_bamboo_sync.py's _resolve_actor, which
    refuses to run --live at all without a resolvable actor precisely so
    this fallback path is never how a real sync actually completes.
    """
    run_full_sync(db_session, _input_with_employees(_four_employee_rows()), mode=MODE_LIVE)

    remaining = _four_employee_rows()[:3]
    result = run_full_sync(db_session, _input_with_employees(remaining), mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "applied"
    assert result.step_results["purge"]["status"] == "skipped_no_actor"

    vanished = db_session.query(Employee).filter_by(bamboo_employee_id="1004").first()
    assert vanished is not None
    assert vanished.status == "Inactive"


def test_leave_history_is_purged_along_with_a_deactivated_employee(db_session):
    admin = _make_admin(db_session)
    rows = [_employee_row("1001", "Nadia Silva"), _employee_row("1002", "Tharindu Perera")]
    run_full_sync(db_session, _input_with_employees(rows, actor_user_id=admin.id), mode=MODE_LIVE)

    emp_1001_before = db_session.query(Employee).filter_by(bamboo_employee_id="1001").first()
    assert db_session.query(LeaveBalanceSnapshot).filter_by(employee_id=emp_1001_before.id).count() == 1
    assert db_session.query(LeaveRequest).filter_by(employee_id=emp_1001_before.id).count() == 1

    # 1001 (the one with the leave balance/request fixture rows from run 1)
    # vanishes next run - run 2's own fixture rows belong to 1002 instead.
    run_full_sync(db_session, _input_with_employees([rows[1]], actor_user_id=admin.id), mode=MODE_LIVE)

    assert db_session.query(Employee).filter_by(bamboo_employee_id="1001").first() is None
    # No orphaned dependents left behind for the purged employee -
    # BambooHR (not this portal) is the system of record for leave
    # history once an employee is inactive.
    remaining_employee_ids = {e.id for e in db_session.query(Employee).all()}
    for snapshot in db_session.query(LeaveBalanceSnapshot).all():
        assert snapshot.employee_id in remaining_employee_ids
    for leave_request in db_session.query(LeaveRequest).all():
        assert leave_request.employee_id in remaining_employee_ids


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
