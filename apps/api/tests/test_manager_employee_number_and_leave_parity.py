"""
Final identifier decision, Sections 3/5/8: manager_employee_number
resolution and leave-parity join-key correctness. See
docs/integrations/bamboohr/BAMBOO_MAPPING.md.
"""
from datetime import date

from app.integrations.bamboo.source import build_sync_input
from app.models.employee import Employee
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest
from app.services.sync.orchestrator import MODE_LIVE, run_full_sync
from tests.test_bamboo_source import _employee_detail_row, _FakeBambooClient


def test_manager_employee_number_resolves_from_the_supervisors_own_ordinary_field(db_session):
    """supervisorEId -> supervisor.bamboo_employee_id -> supervisor.employee_number -> manager_employee_number."""
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}, {"id": "115", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("366", employeeNumber="239"),
                _employee_detail_row(
                    "115",
                    employeeNumber="42",
                    **{"1": "Peter", "2": "Ward", "15": "peter.ward@example.com"},
                ),
            ]
        },
        employee_tables={"366": [], "115": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={"366": {"supervisorEId": "115"}},
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    emp = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "366")
    assert emp["manager_bamboo_id"] == "115"
    assert emp["manager_employee_number"] == "42"
    assert emp["manager_name"] == "Peter Ward"
    assert emp["manager_email"] == "peter.ward@example.com"
    # supervisorEId (115) must never leak into manager_employee_number.
    assert emp["manager_employee_number"] != emp["manager_bamboo_id"]


def test_manager_with_employee_number_but_blank_email_still_resolves(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "2", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1"),
                _employee_detail_row("2", employeeNumber="42", **{"15": ""}),
            ]
        },
        employee_tables={"1": [], "2": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={"1": {"supervisorEId": "2"}},
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    emp = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp["manager_bamboo_id"] == "2"
    assert emp["manager_employee_number"] == "42"
    assert emp["manager_email"] == ""  # blank, but the relationship is not discarded


def test_missing_manager_employee_number_remains_blank_not_guessed(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "2", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1"),
                _employee_detail_row("2", **{"1": "Sup", "2": "Visor"}),  # no employeeNumber
            ]
        },
        employee_tables={"1": [], "2": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={"1": {"supervisorEId": "2"}},
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    emp = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp["manager_bamboo_id"] == "2"
    assert emp["manager_name"] == "Sup Visor"
    assert emp["manager_employee_number"] == ""


def test_manager_employee_number_resolves_via_live_fallback_fetch_too(db_session):
    """The live per-supervisor fallback fetch now requests employeeNumber too, not just name/email."""
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1")]},
        employee_tables={"1": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={
            "1": {"supervisorEId": "999"},
            "999": {"displayName": "Live Sup", "workEmail": "live.sup@example.com", "employeeNumber": "77"},
        },
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    emp = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp["manager_bamboo_id"] == "999"
    assert emp["manager_employee_number"] == "77"
    assert emp["manager_name"] == "Live Sup"


def test_leave_balance_joins_by_employee_number_leave_request_joins_by_bamboo_id_same_uuid(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("366", employeeNumber="239")],
            "Portal Leave Balance Sync": [
                {
                    "employeeNumber": "239",
                    "387": "Active",
                    "4535.7": "64.00",
                    "4535.4": "16.00",
                }
            ],
        },
        employee_tables={"366": [{"id": "row-1", "customClientName": "Acme"}]},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        time_off_requests=[
            {
                "id": "req-1",
                "employeeId": "366",
                "type": {"id": "88"},
                "status": {"status": "approved"},
                "start": "2026-09-01",
                "end": "2026-09-03",
                "amount": {"amount": "8", "unit": "hours"},
            }
        ],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))
    assert report.leave_balances_found == 1
    assert report.leave_requests_found == 1
    assert sync_input.leave_balance_rows[0]["employee_number"] == "239"
    assert sync_input.leave_request_rows[0]["employee_bamboo_id"] == "366"

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="366").one()
    snapshot = db_session.query(LeaveBalanceSnapshot).one()
    request = db_session.query(LeaveRequest).one()
    assert snapshot.employee_id == employee.id
    assert request.employee_id == employee.id


def test_leave_balance_row_with_missing_employee_number_is_skipped_not_fallback_to_bamboo_id(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("366", employeeNumber="239")],
            "Portal Leave Balance Sync": [
                {
                    # No employeeNumber at all on this balance row - must
                    # never be resolved via bamboo id "366" as a fallback.
                    "387": "Active",
                    "4535.7": "64.00",
                    "4535.4": "16.00",
                }
            ],
        },
        employee_tables={"366": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    assert sync_input.leave_balance_rows == []
    assert report.unresolved_leave_balance_employee_numbers >= 1


def test_duplicate_employee_numbers_reported_and_leave_balance_never_resolves_to_either(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "2", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1", employeeNumber="239", **{"15": "a@example.com"}),
                _employee_detail_row("2", employeeNumber="239", **{"15": "b@example.com"}),
            ],
            "Portal Leave Balance Sync": [
                {"employeeNumber": "239", "387": "Active", "4535.7": "10.00", "4535.4": "0.00"}
            ],
        },
        employee_tables={"1": [], "2": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 20))

    assert report.duplicate_employee_numbers == ["239"]
    # A duplicated Employee Number must never resolve a leave balance row
    # to either employee - ambiguous identity is never guessed.
    assert sync_input.leave_balance_rows == []
    assert report.unresolved_leave_balance_employee_numbers >= 1


def test_repeated_sync_creates_no_duplicate_leave_records_with_the_new_join_keys(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "366", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("366", employeeNumber="239")],
            "Portal Leave Balance Sync": [
                {"employeeNumber": "239", "387": "Active", "4535.7": "64.00", "4535.4": "16.00"}
            ],
        },
        employee_tables={"366": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        time_off_requests=[
            {
                "id": "req-1",
                "employeeId": "366",
                "type": {"id": "88"},
                "status": {"status": "approved"},
                "start": "2026-09-01",
                "end": "2026-09-03",
                "amount": {"amount": "8", "unit": "hours"},
            }
        ],
    )

    sync_input_1, _r1 = build_sync_input(client, db_session, as_of=date(2026, 8, 20))
    run_full_sync(db_session, sync_input_1, mode=MODE_LIVE)
    sync_input_2, _r2 = build_sync_input(client, db_session, as_of=date(2026, 8, 20))
    run_full_sync(db_session, sync_input_2, mode=MODE_LIVE)

    assert db_session.query(LeaveBalanceSnapshot).count() == 1
    assert db_session.query(LeaveRequest).count() == 1
