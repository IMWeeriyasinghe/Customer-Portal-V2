"""
v2.12.2 - BambooHR "Portal Employee Sync" duplicate-row fix. Confirms
EMPLOYEE_REPORT_FIELDS no longer requests CLIENT_NAME_FIELD (the
confirmed root cause: requesting a per-Client-Details-engagement field
in this employee-level report made BambooHR return one row per
engagement instead of one row per employee, and a naive last-write-wins
read could silently lose an employee's entire profile - not just
Employee Number - to a blank "ghost" row). Live-confirmed fix: removing
that one field restores exactly one row per employee, every field
populated. See docs/integrations/bamboohr/BAMBOO_MAPPING.md and the investigation plan for the
full live-data evidence this fix is based on.
"""
from datetime import date

from app.integrations.bamboo.source import CLIENT_NAME_FIELD, EMPLOYEE_REPORT_FIELDS, build_sync_input
from tests.test_bamboo_source import _employee_detail_row, _FakeBambooClient


def test_client_name_field_is_no_longer_requested():
    """Direct assertion on the constant list itself - fails immediately
    and obviously if someone re-adds a per-engagement field here."""
    assert CLIENT_NAME_FIELD not in EMPLOYEE_REPORT_FIELDS


def test_single_report_row_resolves_every_employee_level_field(db_session):
    """Baseline regression, extended per the confirmed wider blast radius:
    this bug was never Employee-Number-only - every rep_row-sourced field
    is equally restored by a single, correctly-populated report row."""
    client = _FakeBambooClient(
        list_employees=[{"id": "192", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row(
                    "192",
                    employeeNumber="67",
                    **{
                        "1": "Annalize",
                        "2": "Dabara",
                        "3": "2024-03-11",
                        "4": "Easy IT",
                        "6": "1995-05-31",
                        "13": "+94 77 535 8868",
                        "15": "annalize.dabara@example.com",
                        "17": "Digital Marketing Manager",
                        "387": "Active",
                    },
                )
            ]
        },
        employee_tables={"192": []},
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    row = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "192")
    assert row["employee_number"] == "67"
    assert row["first_name"] == "Annalize"
    assert row["last_name"] == "Dabara"
    assert row["hire_date"] == date(2024, 3, 11)
    assert row["work_email"] == "annalize.dabara@example.com"
    assert row["mobile_phone"] == "+94 77 535 8868"
    assert row["job_title"] == "Digital Marketing Manager"
    assert row["date_of_birth"] == date(1995, 5, 31)
    assert row["status"] == "Active"
    assert report.duplicate_employee_report_rows == []


def test_multi_client_employee_still_gets_every_current_client_assignment(db_session):
    """Client Details / assignment_rows are an entirely separate code
    path from the Portal Employee Sync report fix - must stay unaffected."""
    client = _FakeBambooClient(
        list_employees=[{"id": "560", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("560", employeeNumber="424")]
        },
        employee_tables={
            "560": [
                {"id": "row-1", "customClientName": "Easy IT"},
                {"id": "row-2", "customClientName": "Escape IT"},
            ]
        },
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.employee_client_assignments_found == 2
    client_source_keys = {a["client_source_key"] for a in sync_input.assignment_rows}
    assert client_source_keys == {"easyit", "escapeit"}
    row = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "560")
    assert row["employee_number"] == "424"
    assert report.duplicate_employee_report_rows == []


def test_leave_request_sync_unaffected(db_session):
    """Leave Requests resolve by bamboo_employee_id/employeeId, never
    through report_by_id - confirmed untouched by this fix."""
    client = _FakeBambooClient(
        list_employees=[{"id": "192", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("192", employeeNumber="67")]
        },
        employee_tables={"192": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        time_off_requests=[
            {
                "id": "9122",
                "employeeId": "192",
                "type": {"id": "88"},
                "start": "2026-09-01",
                "end": "2026-09-02",
                "amount": {"amount": "8"},
                "status": {"status": "approved"},
            }
        ],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.leave_requests_found == 1
    assert sync_input.leave_request_rows[0]["employee_bamboo_id"] == "192"


def test_leave_balance_sync_now_resolves_post_fix(db_session):
    """The exact end-to-end regression for the original bug report:
    Employee Number now resolves because exactly one Portal Employee Sync
    row exists, so the Leave Balance join succeeds."""
    client = _FakeBambooClient(
        list_employees=[{"id": "560", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("560", employeeNumber="424")],
            "Portal Leave Balance Sync": [
                {"employeeNumber": "424", "387": "Active", "4535.7": "64.00", "4535.4": "16.00"}
            ],
        },
        employee_tables={"560": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.leave_balances_found == 1
    assert report.unresolved_leave_balance_employee_numbers == 0
    assert sync_input.leave_balance_rows[0]["employee_number"] == "424"


def test_genuine_future_starter_blank_employee_number_stays_blank(db_session):
    """A real future starter with no Employee Number assigned yet must
    never be confused with the duplicate-row bug - nothing to flag."""
    client = _FakeBambooClient(
        list_employees=[{"id": "700"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("700", employeeNumber="", **{"3": "2026-12-01", "387": ""})
            ]
        },
        employee_tables={"700": []},
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 10, 7))

    row = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "700")
    assert row["employee_number"] == ""
    assert report.future_starters_included == 1
    assert report.duplicate_employee_report_rows == []


def test_canary_fires_on_a_synthetic_duplicate_row(db_session):
    """Proves the visibility mechanism itself works, independent of
    whether CLIENT_NAME_FIELD is the current trigger - a future
    regression (e.g. a different per-engagement field added later) is
    never silent again."""
    client = _FakeBambooClient(
        list_employees=[{"id": "999", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("999", employeeNumber="1234"),
                {"id": "999"},  # synthetic ghost row, simulating a future regression
            ]
        },
        employee_tables={"999": []},
    )

    _, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.duplicate_employee_report_rows == ["999"]


def test_the_five_named_employees_full_profile(db_session):
    """Reproduces the exact live-confirmed shape for all five real
    employees this fix was built for - every field populated, not just
    employee_number."""
    employees = [
        ("192", "67", "Annalize", "Dabara", "2024-03-11", "Easy IT", "1995-05-31",
         "+94 77 535 8868", "annalize.dabara@dijitalteam.com", "Digital Marketing Manager"),
        ("560", "424", "Dhilshan", "Mohamed", "2026-05-01", "Escape IT", "1994-01-04",
         "+94 76 543 2645", "dhilshan.mohamed@dijitalteam.com", "Accountant"),
        ("382", "240", "Warnakula", "Warnakula", "2025-04-21", "Rivercity Solutions", "1994-09-21",
         "+94 77 894 9714", "chamara.warnakula@dijitalteam.com", "Infrastructure Support Engineer"),
        ("237", "114", "Nishanthan", "Fernando", "2024-06-24", "SystemCraft", "1993-07-29",
         "+94 77 129 2478", "nishanthan.fernando@dijitalteam.com", "Senior Systems Support Engineer"),
        ("622", "495", "Luckshmi", "Dhananjayan", "2026-09-14", "Stamp Loyalty", "1996-12-27",
         "+94 70 494 9603", "Luckshmi.Dhananjayan@dijitalteam.com", "Senior Software Engineer"),
    ]
    list_employees = [{"id": emp_id, "status": "Active"} for emp_id, *_ in employees]
    report_rows = [
        _employee_detail_row(
            emp_id,
            employeeNumber=number,
            **{
                "1": first, "2": last, "3": hire, "4": dept, "6": dob,
                "13": phone, "15": email, "17": title, "387": "Active",
            },
        )
        for emp_id, number, first, last, hire, dept, dob, phone, email, title in employees
    ]
    employee_tables = {emp_id: [] for emp_id, *_ in employees}

    client = _FakeBambooClient(
        list_employees=list_employees,
        custom_reports={"Portal Employee Sync": report_rows},
        employee_tables=employee_tables,
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 10, 7))

    rows_by_id = {r["bamboo_employee_id"]: r for r in sync_input.employee_rows}
    for emp_id, number, first, last, hire, _dept, dob, phone, email, title in employees:
        row = rows_by_id[emp_id]
        assert row["employee_number"] == number
        assert row["first_name"] == first
        assert row["last_name"] == last
        assert row["hire_date"] == date.fromisoformat(hire)
        assert row["work_email"] == email
        assert row["mobile_phone"] == phone
        assert row["job_title"] == title
        assert row["date_of_birth"] == date.fromisoformat(dob)
        assert row["status"] == "Active"
    assert report.duplicate_employee_report_rows == []
