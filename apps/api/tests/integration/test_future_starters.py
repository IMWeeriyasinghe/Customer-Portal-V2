"""
End-to-end future-starter eligibility, persistence, transition, and
cancellation via the real sync pipeline (Task 4).
"""
from datetime import date

from app.models.employee import Employee
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync

AS_OF = date(2026, 8, 21)


def _future_starter_row(**overrides) -> dict:
    row = {
        "bamboo_employee_id": "f1",
        "display_name": "Future Person",
        "first_name": "Future",
        "last_name": "Person",
        "status": "Inactive",
        "employment_lifecycle_state": "FUTURE_STARTER",
        "hire_date": date(2026, 9, 15),
        "work_email": "",
        "job_title": "",
    }
    row.update(overrides)
    return row


def test_confirmed_future_starter_is_persisted(db_session):
    sync_input = SyncInput(employee_rows=[_future_starter_row()], as_of=AS_OF)
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="f1").one()
    assert employee.employment_lifecycle_state == "FUTURE_STARTER"
    assert employee.status == "Inactive"
    assert employee.hire_date == date(2026, 9, 15)


def test_future_starter_persists_without_email_or_job_title(db_session):
    sync_input = SyncInput(employee_rows=[_future_starter_row(work_email="", job_title="")], as_of=AS_OF)
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="f1").one()
    assert employee.work_email == ""
    assert employee.job_title == ""
    assert employee.employment_lifecycle_state == "FUTURE_STARTER"


def test_ordinary_inactive_employee_is_never_persisted(db_session):
    row = _future_starter_row(employment_lifecycle_state="INACTIVE", hire_date=None)
    sync_input = SyncInput(employee_rows=[row], as_of=AS_OF)
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert db_session.query(Employee).filter_by(bamboo_employee_id="f1").first() is None


def test_future_starter_transitions_to_active_without_duplication(db_session):
    run_full_sync(db_session, SyncInput(employee_rows=[_future_starter_row()], as_of=AS_OF), mode=MODE_LIVE)

    # Hire date arrives, BambooHR now reports them Active.
    active_row = _future_starter_row(
        status="Active", employment_lifecycle_state="ACTIVE", work_email="future@example.com"
    )
    run_full_sync(
        db_session, SyncInput(employee_rows=[active_row], as_of=date(2026, 9, 16)), mode=MODE_LIVE
    )

    all_rows = db_session.query(Employee).filter_by(bamboo_employee_id="f1").all()
    assert len(all_rows) == 1
    assert all_rows[0].status == "Active"
    assert all_rows[0].employment_lifecycle_state == "ACTIVE"
    assert all_rows[0].work_email == "future@example.com"


def test_cancelled_future_starter_is_reconciled_to_inactive(db_session):
    other_active = {
        "bamboo_employee_id": "a1",
        "display_name": "Other Person",
        "first_name": "Other",
        "last_name": "Person",
        "status": "Active",
        "employment_lifecycle_state": "ACTIVE",
    }
    run_full_sync(
        db_session,
        SyncInput(employee_rows=[_future_starter_row(), other_active], as_of=AS_OF),
        mode=MODE_LIVE,
    )

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="f1").one()
    assert employee.employment_lifecycle_state == "FUTURE_STARTER"

    # Hire cancelled - BambooHR no longer reports f1 at all this run (a1
    # still reported, so the "reported zero employees" safety guard never
    # triggers - this genuinely exercises the reconciliation path, not
    # the guard).
    run_full_sync(
        db_session,
        SyncInput(employee_rows=[other_active], as_of=date(2026, 9, 1)),
        mode=MODE_LIVE,
    )

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="f1").one()
    assert employee.status == "Inactive"
    assert employee.employment_lifecycle_state == "INACTIVE"
