"""
Fixture-based tests for the fetch-and-normalize glue (app/integrations/
bamboo/source.py). Uses a fake in-memory stand-in for BambooHRClient - no
network access, no real BambooHR dependency - shaped exactly like what the
real client's methods return (see tests/test_bamboo_client.py for the
client's own contract tests).
"""
from datetime import date

from app.integrations.bamboo.source import build_sync_input


class _FakeBambooClient:
    def __init__(
        self,
        *,
        list_employees=None,
        custom_reports=None,
        employee_tables=None,
        time_off_types=None,
        time_off_requests=None,
        directory=None,
        employee_fields=None,
        pending_time_off_requests=None,
    ):
        self._list_employees = list_employees or []
        self._custom_reports = custom_reports or {}
        self._employee_tables = employee_tables or {}
        self._time_off_types = time_off_types or []
        self._time_off_requests = time_off_requests or []
        self._pending_time_off_requests = pending_time_off_requests
        self.time_off_calls: list[tuple[str, str, str | None]] = []
        self._directory = directory or []
        # {employee_id: {"supervisorEId": "...", "displayName": "...", "workEmail": "..."}}
        self._employee_fields = employee_fields or {}

    def list_employees(self):
        return self._list_employees

    def get_directory(self):
        return self._directory

    def get_custom_report(self, *, title, fields):
        return self._custom_reports.get(title, [])

    def get_employee_table(self, *, employee_id, table_alias):
        if employee_id in self._employee_tables:
            return self._employee_tables[employee_id]
        raise KeyError(f"no fixture for employee {employee_id}")

    def get_time_off_types(self):
        return self._time_off_types

    def get_time_off_requests(self, *, start, end, status=None):
        self.time_off_calls.append((start, end, status))
        if status == "requested" and self._pending_time_off_requests is not None:
            return self._pending_time_off_requests
        return self._time_off_requests

    def get_employee_fields(self, *, employee_id, fields):
        row = self._employee_fields.get(employee_id, {})
        return {f: row[f] for f in fields if f in row}


def _employee_detail_row(emp_id: str, **overrides) -> dict:
    row = {
        "id": emp_id,
        "1": "Nadia",
        "2": "Silva",
        "15": "nadia.silva@example.com",
        "17": "Engineer",
        "387": "Active",
    }
    row.update(overrides)
    return row


def test_build_sync_input_resolves_client_from_client_details_table(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001")]},
        employee_tables={
            "1001": [
                {
                    "id": "row-1",
                    "customClientName": "Acme Corp",
                    "customAustralianWorkingDaysandHours": "Jane Client Manager",
                    "customManagerEmail": "jane.cm@acme.example",
                    "customManagerPhoneNumber": "+61 400 000 000",
                    "customWorkPattern1": "5 days",
                    "customPublicHolidayCalendar": "NSW",
                }
            ]
        },
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.employees_found == 1
    assert report.active_employees == 1
    assert report.clients_found == 1
    assert report.employee_client_assignments_found == 1
    assert report.failed_client_detail_fetches == 0
    assert sync_input.client_rows[0]["name"] == "Acme Corp"
    assignment = sync_input.assignment_rows[0]
    assert assignment["employee_bamboo_id"] == "1001"
    # Per-CLIENT-ENGAGEMENT Client Manager identity, read from the Client
    # Details row itself - never from the employee custom report (the
    # confirmed root cause of employees.manager_name/manager_email always
    # being empty - see docs/integrations/bamboohr/BAMBOO_MAPPING.md).
    assert assignment["client_manager_name"] == "Jane Client Manager"
    assert assignment["client_manager_email"] == "jane.cm@acme.example"
    assert assignment["client_manager_phone"] == "+61 400 000 000"
    assert assignment["work_pattern"] == "5 days"
    assert assignment["public_holiday_calendar"] == "NSW"
    # The employee-level mirror picks up the primary (only) assignment's values.
    assert sync_input.employee_rows[0]["work_pattern"] == "5 days"
    assert sync_input.employee_rows[0]["public_holiday_calendar"] == "NSW"
    # manager_name/manager_email are the Reports To identity, not the
    # Client Manager - blank here since no supervisorEId was mocked.
    assert sync_input.employee_rows[0]["manager_email"] == ""


def test_build_sync_input_photo_and_phone(db_session):
    """photoUrl: list-employees wins, directory is the fallback (matches the legacy sync's merge order)."""
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active", "photoUrl": "https://bamboo.example/photo-list.jpg"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001", **{"13": "+94 71 234 5678"})]},
        employee_tables={"1001": [{"id": "row-1", "customClientName": "Acme Corp"}]},
        directory=[{"id": "1001", "photoUrl": "https://bamboo.example/photo-directory.jpg"}],
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    row = sync_input.employee_rows[0]
    assert row["photo_url"] == "https://bamboo.example/photo-list.jpg"
    assert row["mobile_phone"] == "+94 71 234 5678"


def test_build_sync_input_photo_falls_back_to_directory(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001")]},
        employee_tables={"1001": [{"id": "row-1", "customClientName": "Acme Corp"}]},
        directory=[{"id": "1001", "photoUrl": "https://bamboo.example/photo-directory.jpg"}],
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert sync_input.employee_rows[0]["photo_url"] == "https://bamboo.example/photo-directory.jpg"


def test_build_sync_input_bench_department_with_no_client_details_rows(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "2002", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("2002", **{"4": "Internal Bench"})]},
        employee_tables={"2002": []},
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.internal_bench_count == 1
    assert sync_input.assignment_rows[0]["client_source_key"] == "internalbench"


def test_build_sync_input_unresolved_client_is_reported_not_defaulted(db_session):
    """The legacy 'every blank client resolves to Dijital Team' bug must not be ported (FLOW.md §7)."""
    client = _FakeBambooClient(
        list_employees=[{"id": "3003", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("3003", **{"4": "Some Unmapped Dept"})]},
        employee_tables={"3003": []},
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert sync_input.assignment_rows == []
    assert report.unmatched_client_values == ["Some Unmapped Dept"]


def test_build_sync_input_transient_client_details_failure_is_not_a_bench_signal(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "4004", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("4004")]},
        employee_tables={},  # get_employee_table raises KeyError for 4004 -> simulated fetch failure
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.failed_client_detail_fetches == 1
    assert "4004" in sync_input.fetch_failed_employee_bamboo_ids
    assert sync_input.assignment_rows == []


def test_build_sync_input_leave_balances_and_requests(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "5005", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("5005", employeeNumber="5555")],
            "Portal Leave Balance Sync": [
                {
                    "employeeNumber": "5555",
                    "387": "Active",
                    "4535.7": "64.00",
                    "4535.4": "16.00",
                    "4526.7": "8.00",
                    "4526.4": "0.00",
                }
            ],
        },
        employee_tables={"5005": [{"id": "row-1", "customClientName": "Acme Corp"}]},
        time_off_types=[
            {"id": "88", "name": "Leave", "units": "hours"},
            {"id": "86", "name": "TOIL", "units": "hours"},
        ],
        time_off_requests=[
            {
                "id": "req-1",
                "employeeId": "5005",
                "type": {"id": "88"},
                "status": {"status": "approved"},
                "start": "2026-09-01",
                "end": "2026-09-03",
                "amount": {"amount": "24", "unit": "hours"},
            }
        ],
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.leave_types_found == 2
    assert report.leave_balances_found == 2
    balances_by_type = {r["bamboo_type_id"]: r for r in sync_input.leave_balance_rows}
    assert balances_by_type["88"]["balance"] == 64.0
    assert balances_by_type["88"]["used_year_to_date"] == 16.0
    assert balances_by_type["88"]["client_source_key"] == "acmecorp"
    # Resolved by Employee Number, not BambooHR id - the leave balance
    # report is keyed by employeeNumber (docs/integrations/bamboohr/BAMBOO_MAPPING.md).
    assert balances_by_type["88"]["employee_number"] == "5555"
    assert "employee_bamboo_id" not in balances_by_type["88"]

    assert report.leave_requests_found == 1
    assert sync_input.leave_request_rows[0]["bamboo_request_id"] == "req-1"
    assert sync_input.leave_request_rows[0]["status"] == "approved"
    assert sync_input.leave_request_rows[0]["amount"] == 24.0


def test_build_sync_input_inactive_employee_excluded_from_persistence_entirely(db_session):
    """
    Active-employees-only platform database
    (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md): a confirmed-inactive
    employee is counted in the reconciliation report (for transparency)
    but never appears in sync_input.employee_rows at all - not even
    with their real Inactive/Terminated status - since that list feeds
    sync_employees_stage directly and only Active rows may ever reach
    it. Their non-existent Client Details/leave data is correctly
    excluded too (unchanged from before this correction).
    """
    client = _FakeBambooClient(
        list_employees=[{"id": "6006", "status": "Terminated"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("6006", **{"387": "Terminated"})]},
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.inactive_employees == 1
    assert report.active_employees == 0
    assert sync_input.employee_rows == []
    assert sync_input.assignment_rows == []


# --- display_name resolution at the source-normalization layer -------------
# The FINAL precedence (app/services/display_name.py): multi-part Preferred
# Name verbatim -> single-part Preferred Name + legal last name -> legal
# "first last" -> existing displayName -> email -> "". The resolved value
# is computed BEFORE persistence, never left blank for the API layer to
# paper over on every read.


def test_display_name_prefers_legal_first_last_over_raw_bamboo_displayname(db_session):
    # No Preferred Name -> legal "first last" wins over the tenant's raw
    # (abbreviated) displayName.
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active", "displayName": "N. Silva"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001")]},
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    assert sync_input.employee_rows[0]["display_name"] == "Nadia Silva"
    assert sync_input.employee_rows[0]["preferred_name"] == ""


def test_display_name_uses_bamboo_displayname_only_when_first_and_last_blank(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active", "displayName": "N. Silva"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001", **{"1": "", "2": ""})]},
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    assert sync_input.employee_rows[0]["display_name"] == "N. Silva"


def test_display_name_falls_back_to_first_last_when_bamboo_displayname_blank(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001")]},
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    assert sync_input.employee_rows[0]["display_name"] == "Nadia Silva"


def test_preferred_name_from_directory_single_part_pairs_with_legal_last(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        directory=[{"id": "1001", "preferredName": "Maddie", "photoUrl": ""}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("1001", **{"1": "Madushanka", "2": "Weeriyasinghe"})]
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    row = sync_input.employee_rows[0]
    assert row["preferred_name"] == "Maddie"
    assert row["display_name"] == "Maddie Weeriyasinghe"


def test_preferred_name_from_directory_two_part_used_verbatim(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        directory=[{"id": "1001", "preferredName": "Maddie Weeriyasinghe", "photoUrl": ""}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("1001", **{"1": "Madushanka", "2": "Weeriyasinghe"})]
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    row = sync_input.employee_rows[0]
    assert row["preferred_name"] == "Maddie Weeriyasinghe"
    # verbatim - surname not duplicated
    assert row["display_name"] == "Maddie Weeriyasinghe"


def test_preferred_name_falls_back_to_list_employees_when_directory_row_missing(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active", "preferredName": "Maddie"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("1001", **{"1": "Madushanka", "2": "Weeriyasinghe"})]
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    row = sync_input.employee_rows[0]
    assert row["preferred_name"] == "Maddie"
    assert row["display_name"] == "Maddie Weeriyasinghe"


def test_blank_preferred_name_leaves_display_name_as_legal_first_last(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        directory=[{"id": "1001", "preferredName": "   ", "photoUrl": ""}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1001")]},
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    row = sync_input.employee_rows[0]
    assert row["preferred_name"] == ""
    assert row["display_name"] == "Nadia Silva"


def test_single_part_preferred_name_equal_to_last_name_uses_legal_order(db_session):
    # BambooHR preferredName carrying just the surname ("Afra"/"Afra") must
    # persist "Mohamed Afra", never "Afra Afra".
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        directory=[{"id": "1001", "preferredName": "Afra", "photoUrl": ""}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1001", **{"1": "Mohamed", "2": "Afra"})
            ]
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    row = sync_input.employee_rows[0]
    assert row["preferred_name"] == "Afra"
    assert row["display_name"] == "Mohamed Afra"


def test_single_part_preferred_name_equal_to_last_name_is_case_insensitive(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        directory=[{"id": "1001", "preferredName": "aziz", "photoUrl": ""}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1001", **{"1": "Shahid", "2": "Aziz"})
            ]
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    row = sync_input.employee_rows[0]
    assert row["preferred_name"] == "aziz"
    assert row["display_name"] == "Shahid Aziz"


def test_display_name_falls_back_to_email_when_no_name_available(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("1001", **{"1": "", "2": ""})],
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    assert sync_input.employee_rows[0]["display_name"] == "nadia.silva@example.com"


def test_display_name_persists_blank_never_the_unnamed_placeholder_when_nothing_resolves(db_session):
    """The sync/persistence layer must never write the literal 'Unnamed
    employee' string - that placeholder belongs only to the UI/API read
    layer (app/api/v1/staff.py, app/api/v1/leave.py). A row with no
    resolvable name/email at all is persisted with a genuinely blank
    display_name, distinguishable from a resolved one."""
    client = _FakeBambooClient(
        list_employees=[{"id": "1001", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("1001", **{"1": "", "2": "", "15": ""})],
        },
    )
    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))
    assert sync_input.employee_rows[0]["display_name"] == ""
    assert "Unnamed" not in sync_input.employee_rows[0]["display_name"]


def test_build_sync_input_leave_balance_accrual_fields_are_authoritative_and_blank_is_none(db_session):
    """Backlog #2: BambooHR's accrual metrics (.1 accrued, .3 available,
    .5 scheduled, .6 adjustments, .8 effective date) are carried through
    verbatim per field group - a blank metric is None, never a fabricated 0."""
    client = _FakeBambooClient(
        list_employees=[{"id": "5005", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [_employee_detail_row("5005", employeeNumber="5555")],
            "Portal Leave Balance Sync": [
                {
                    "employeeNumber": "5555",
                    "387": "Active",
                    "4535.1": "1,152.40",
                    "4535.3": "60.50",
                    "4535.4": "16.00",
                    "4535.5": "3.50",
                    "4535.6": "-2.00",
                    "4535.7": "64.00",
                    "4535.8": "2026-08-01",
                    "4526.1": "",
                    "4526.3": "",
                    "4526.7": "8.00",
                }
            ],
        },
        employee_tables={"5005": [{"id": "row-1", "customClientName": "Acme Corp"}]},
        time_off_types=[
            {"id": "88", "name": "Leave", "units": "hours"},
            {"id": "86", "name": "TOIL", "units": "hours"},
        ],
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    by_type = {r["bamboo_type_id"]: r for r in sync_input.leave_balance_rows}
    leave = by_type["88"]
    assert leave["time_accrued"] == 1152.4
    assert leave["available_balance"] == 60.5
    assert leave["time_scheduled"] == 3.5
    assert leave["adjustments"] == -2.0
    assert leave["balance_effective_date"] == date(2026, 8, 1)
    assert leave["balance"] == 64.0

    toil = by_type["86"]
    assert toil["balance"] == 8.0
    for field in ("time_accrued", "available_balance", "time_scheduled", "adjustments", "balance_effective_date"):
        assert toil[field] is None, field


def test_build_sync_input_also_discovers_future_pending_requests_deduplicated(db_session):
    """v2.28.0 CP-03: a second status=requested fetch (today -> 31 Dec next year)
    finds next-year pending leave; a request in both fetches is kept once and the
    approval metadata (updated, actions, request_version) is captured."""
    base = {"employeeId": "6006", "type": {"id": "88"}, "amount": {"amount": "8", "unit": "hours"}}
    current = {**base, "id": "req-a", "status": {"status": "requested"},
               "start": "2026-12-20", "end": "2026-12-20",
               "updated": "2026-12-01T09:00:00Z", "actions": {"approve": True, "bypass": True}}
    future = {**base, "id": "req-b", "status": {"status": "requested"}, "start": "2027-01-05", "end": "2027-01-05"}
    client = _FakeBambooClient(
        list_employees=[{"id": "6006", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("6006")]},
        employee_tables={"6006": [{"id": "row-1", "customClientName": "Acme Corp"}]},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        time_off_requests=[current],
        pending_time_off_requests=[current, future],
    )

    sync_input, _report = build_sync_input(client, db_session, as_of=date(2026, 12, 10))

    assert ("2026-12-10", "2027-12-31", "requested") in client.time_off_calls
    ids = [r["bamboo_request_id"] for r in sync_input.leave_request_rows]
    assert sorted(ids) == ["req-a", "req-b"]
    row_a = next(r for r in sync_input.leave_request_rows if r["bamboo_request_id"] == "req-a")
    assert row_a["approve_action"] is True and row_a["bypass_action"] is True
    assert row_a["bamboo_updated_at"] is not None
    assert len(row_a["request_version"]) == 64
