"""
Company Employee Number vs BambooHR internal Employee ID (final
identifier decision - docs/integrations/bamboohr/BAMBOO_MAPPING.md). These are two distinct
BambooHR identifiers for the same person and must never be conflated:
bamboo_employee_id ("id") is BambooHR's own record id and the sole
lookup/match key this platform uses; employee_number ("employeeNumber")
is a separate, human-facing company identifier, persisted alongside but
never used for matching or lookups anywhere.
"""
from datetime import date

from app.integrations.bamboo.source import build_sync_input
from app.models.employee import Employee
from app.services.sync.orchestrator import MODE_LIVE, run_full_sync
from tests.test_bamboo_source import _employee_detail_row, _FakeBambooClient


def test_employee_number_is_captured_separately_from_bamboo_employee_id(db_session):
    """Mirrors the confirmed real-world case: bamboo id 366, employee number 239 for the same person."""
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("366", employeeNumber="239")]},
        employee_tables={"366": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    emp_row = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "366")
    assert emp_row["bamboo_employee_id"] == "366"
    assert emp_row["employee_number"] == "239"
    assert emp_row["bamboo_employee_id"] != emp_row["employee_number"]


def test_employee_number_persists_to_the_database_distinct_from_bamboo_id(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("366", employeeNumber="239")]},
        employee_tables={"366": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )
    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="366").one()
    assert employee.employee_number == "239"


def test_missing_employee_number_is_left_blank_not_guessed(db_session):
    """BambooHR reports no employee number - never defaulted to bamboo_employee_id or anything else."""
    client = _FakeBambooClient(
        list_employees=[{"id": "500", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("500")]},
        employee_tables={"500": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    emp_row = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "500")
    assert emp_row["employee_number"] == ""


def test_two_employees_with_swapped_looking_ids_are_never_confused(db_session):
    """
    Employee A's bamboo id equals Employee B's employee number (366 vs
    239 style overlap potential) - each employee's own two identifiers
    must stay correctly paired, never cross-matched.
    """
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}, {"id": "239", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("366", employeeNumber="239", **{"15": "person.a@example.com"}),
                _employee_detail_row("239", employeeNumber="777", **{"15": "person.b@example.com"}),
            ]
        },
        employee_tables={"366": [], "239": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    person_a = db_session.query(Employee).filter_by(bamboo_employee_id="366").one()
    person_b = db_session.query(Employee).filter_by(bamboo_employee_id="239").one()

    assert person_a.employee_number == "239"
    assert person_b.employee_number == "777"
    assert person_a.work_email == "person.a@example.com"
    assert person_b.work_email == "person.b@example.com"
