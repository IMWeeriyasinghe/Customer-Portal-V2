"""
Active-employees-only platform database (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md,
correction superseding "upsert everyone, purge later"). Proves, end to
end through build_sync_input -> run_full_sync, that a BambooHR employee
who is not confirmed Active never enters platform persistence at all -
not a create-then-purge round trip, not even within the same
transaction. Complements:
  - tests/test_bamboo_source.py::test_build_sync_input_inactive_employee_excluded_from_persistence_entirely
    (build_sync_input's own contract, in isolation)
  - tests/integration/test_sync_purge.py (the purge stage itself, once an
    employee is already confirmed-inactive in the DB)
  - tests/integration/test_sync_reconciliation.py (the soft-deactivate-
    then-purge path for an employee who WAS active and later vanishes)
"""
from datetime import date

from app.integrations.bamboo.source import build_sync_input
from app.models.employee import Employee
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync
from tests.test_bamboo_source import _employee_detail_row, _FakeBambooClient


def test_a_never_before_seen_inactive_employee_is_never_inserted_even_temporarily(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "2", "status": "Terminated"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1"),
                _employee_detail_row("2", **{"387": "Terminated"}),
            ]
        },
        employee_tables={"1": [], "2": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))
    assert report.active_employees == 1
    assert report.inactive_employees == 1
    assert {row["bamboo_employee_id"] for row in sync_input.employee_rows} == {"1"}

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert result.status == "SUCCESS"
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1").first() is not None
    assert db_session.query(Employee).filter_by(bamboo_employee_id="2").first() is None


def test_a_never_before_seen_unknown_status_employee_is_never_inserted(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "3", "status": "SomeGarbageValue"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1"),
                _employee_detail_row("3", **{"387": "SomeGarbageValue"}),
            ]
        },
        employee_tables={"1": [], "3": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))
    assert report.unknown_status_employees == 1
    assert {row["bamboo_employee_id"] for row in sync_input.employee_rows} == {"1"}

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert db_session.query(Employee).filter_by(bamboo_employee_id="3").first() is None


def test_sync_employees_stage_defensively_skips_a_non_active_row_even_if_a_caller_includes_one(db_session):
    """
    Defense in depth: even a hand-built SyncInput that (incorrectly)
    includes a non-Active row must never result in an insert -
    sync_employees_stage never trusts the caller's filtering alone for
    something this consequential.
    """
    sync_input = SyncInput(
        employee_rows=[
            {"bamboo_employee_id": "1", "display_name": "Active One", "status": "Active"},
            {"bamboo_employee_id": "2", "display_name": "Should Never Persist", "status": "Terminated"},
            {"bamboo_employee_id": "3", "display_name": "Should Never Persist Either", "status": "Unknown"},
        ],
        as_of=date(2026, 8, 20),
    )

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert result.step_results["employees"]["skipped_not_active"] == 2
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1").first() is not None
    assert db_session.query(Employee).filter_by(bamboo_employee_id="2").first() is None
    assert db_session.query(Employee).filter_by(bamboo_employee_id="3").first() is None


def test_existing_active_employee_is_never_updated_from_a_non_active_source_row(db_session):
    """
    An employee already Active in the DB must never have their other
    fields overwritten by a stray non-Active row (the controlled removal
    process - soft-deactivate then purge - is the only path allowed to
    act on a status change; a plain upsert with inactive data must be a
    complete no-op against an existing row).
    """
    seed = SyncInput(
        employee_rows=[
            {
                "bamboo_employee_id": "1",
                "display_name": "Original Name",
                "job_title": "Original Title",
                "status": "Active",
            }
        ],
        as_of=date(2026, 8, 20),
    )
    run_full_sync(db_session, seed, mode=MODE_LIVE)

    poisoned = SyncInput(
        employee_rows=[
            {
                "bamboo_employee_id": "1",
                "display_name": "Poisoned Name",
                "job_title": "Poisoned Title",
                "status": "Terminated",
            }
        ],
        as_of=date(2026, 8, 20),
    )
    run_full_sync(db_session, poisoned, mode=MODE_LIVE)

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="1").one()
    assert employee.display_name == "Original Name"
    assert employee.job_title == "Original Title"
    assert employee.status == "Active"
