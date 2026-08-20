"""
UAT BambooHR mapping correction - Reports To / Diji BP and per-client
Client Manager. Reproduces the legacy-verified evidence examples (never
hard-coded as real people - synthetic ids/names only) and the required
test matrix: an employee with one client and one BP; two clients and the
same BP; two clients with different Client Managers; missing Reports To
email; missing Client Manager email.
"""
from datetime import date

from app.integrations.bamboo.source import build_sync_input
from tests.test_bamboo_source import _employee_detail_row, _FakeBambooClient


def test_employee_with_one_client_and_one_bp_resolves_reports_to(db_session):
    """Mirrors the legacy-verified chain: employee -> supervisorEId -> supervisor's own name/email."""
    client = _FakeBambooClient(
        list_employees=[{"id": "192", "status": "Active"}, {"id": "437", "status": "Active"}],
        # 437 (the supervisor) deliberately has no "Portal Employee Sync"
        # row - this exercises the live per-supervisor fallback fetch
        # (get_employee_fields), not the in-memory bulk index, since 437
        # never lands in employee_identity_index without a work_email
        # from the custom report.
        custom_reports={"Portal Employee Sync": [_employee_detail_row("192")]},
        employee_tables={"192": [{"id": "row-1", "customClientName": "Wil Valor"}], "437": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={
            "192": {"supervisorEId": "437"},
            "437": {"displayName": "Kankanamge Gayathri", "workEmail": "poornima.gayathri@example.com"},
        },
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    emp_192 = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "192")
    assert emp_192["manager_bamboo_id"] == "437"
    assert emp_192["manager_name"] == "Kankanamge Gayathri"
    assert emp_192["manager_email"] == "poornima.gayathri@example.com"


def test_employee_with_two_clients_and_the_same_bp(db_session):
    """Mirrors Dhilshan/560: two Client Details rows, both reporting to the same supervisor."""
    client = _FakeBambooClient(
        list_employees=[{"id": "560", "status": "Active"}, {"id": "437", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("560")]},
        employee_tables={
            "560": [
                {"id": "row-1", "customClientName": "Easy IT"},
                {"id": "row-2", "customClientName": "Escape IT"},
            ],
            "437": [],
        },
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={
            "560": {"supervisorEId": "437"},
            "437": {"displayName": "Kankanamge Gayathri", "workEmail": "poornima.gayathri@example.com"},
        },
    )

    sync_input, report = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assert report.employee_client_assignments_found == 2
    emp_560 = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "560")
    assert emp_560["manager_email"] == "poornima.gayathri@example.com"
    client_names = {c["name"] for c in sync_input.client_rows}
    assert {"Easy IT", "Escape IT"} <= client_names


def test_employee_with_two_clients_and_different_client_managers(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "192", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("192")]},
        employee_tables={
            "192": [
                {
                    "id": "row-1",
                    "customClientName": "Wil Valor",
                    "customManagerEmail": "markferguson@wilvalor.example",
                    "customAustralianWorkingDaysandHours": "Mark Ferguson",
                },
                {
                    "id": "row-2",
                    "customClientName": "Easy IT",
                    "customManagerEmail": "jeremy.gumley@easyit.example",
                    "customAustralianWorkingDaysandHours": "Jeremy Gumley",
                },
            ]
        },
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    by_client_key = {a["client_source_key"]: a for a in sync_input.assignment_rows}
    wil_valor = next(a for a in sync_input.assignment_rows if a["client_manager_name"] == "Mark Ferguson")
    easy_it = next(a for a in sync_input.assignment_rows if a["client_manager_name"] == "Jeremy Gumley")
    assert wil_valor["client_manager_email"] == "markferguson@wilvalor.example"
    assert easy_it["client_manager_email"] == "jeremy.gumley@easyit.example"
    assert wil_valor["client_source_key"] != easy_it["client_source_key"]
    assert len(by_client_key) == 2


def test_missing_reports_to_email_preserves_id_and_name_but_leaves_email_blank(db_session):
    """
    UAT requirement: if the manager exists but the API key cannot see
    their email, preserve the manager id and name and leave email null -
    never discard the whole identity just because email is invisible.
    """
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "2", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1")]},
        employee_tables={"1": [{"id": "row-1", "customClientName": "Acme"}], "2": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={
            "1": {"supervisorEId": "2"},
            "2": {"displayName": "Sup Person"},  # no workEmail
        },
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    emp_1 = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp_1["manager_bamboo_id"] == "2"
    assert emp_1["manager_name"] == "Sup Person"
    assert emp_1["manager_email"] == ""


def test_supervisor_id_with_no_resolvable_identity_at_all_leaves_manager_fields_blank(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1")]},
        employee_tables={"1": [{"id": "row-1", "customClientName": "Acme"}]},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        employee_fields={"1": {"supervisorEId": "999"}},  # 999 not resolvable at all
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    emp_1 = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp_1["manager_email"] == ""
    assert emp_1["manager_name"] == ""
    assert emp_1["manager_bamboo_id"] == ""


def test_supervisor_resolved_from_the_in_memory_index_without_a_second_api_call(db_session):
    """
    UAT requirement: avoid one API request per employee when a full
    employee index can resolve the manager information - a supervisor
    who is already part of this run's own fetched employee population
    (with a real work email) must resolve purely from that in-memory
    index, never triggering get_employee_fields for their own identity.
    """
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}, {"id": "2", "status": "Active"}],
        custom_reports={
            "Portal Employee Sync": [
                _employee_detail_row("1"),
                _employee_detail_row(
                    "2", **{"1": "Index", "2": "Supervisor", "15": "index.supervisor@example.com"}
                ),
            ]
        },
        employee_tables={"1": [{"id": "row-1", "customClientName": "Acme"}], "2": []},
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
        # No employee_fields entry for "2" at all - if the sync tried to
        # live-resolve supervisor 2's identity it would get nothing back
        # (the fake client returns {} for any id without a fixture),
        # proving the in-memory index path was actually used.
        employee_fields={"1": {"supervisorEId": "2"}},
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    emp_1 = next(r for r in sync_input.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp_1["manager_bamboo_id"] == "2"
    assert emp_1["manager_name"] == "Index Supervisor"
    assert emp_1["manager_email"] == "index.supervisor@example.com"


def test_missing_client_manager_email_leaves_field_blank_not_guessed(db_session):
    client = _FakeBambooClient(
        list_employees=[{"id": "1", "status": "Active"}],
        custom_reports={"Portal Employee Sync": [_employee_detail_row("1")]},
        employee_tables={"1": [{"id": "row-1", "customClientName": "Acme"}]},  # no manager fields at all
        time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
    )

    sync_input, _ = build_sync_input(client, db_session, as_of=date(2026, 8, 19))

    assignment = sync_input.assignment_rows[0]
    assert assignment["client_manager_email"] == ""
    assert assignment["client_manager_name"] == ""


def test_reports_to_changes_while_client_stays_the_same_updates_manager(db_session):
    """A repeated sync with a different supervisorEId must refresh, not stick to a stale value."""
    def make_client(supervisor_id: str, supervisor_email: str) -> _FakeBambooClient:
        return _FakeBambooClient(
            list_employees=[{"id": "1", "status": "Active"}, {"id": supervisor_id, "status": "Active"}],
            custom_reports={"Portal Employee Sync": [_employee_detail_row("1")]},
            employee_tables={"1": [{"id": "row-1", "customClientName": "Acme"}], supervisor_id: []},
            time_off_types=[{"id": "88", "name": "Leave", "units": "hours"}],
            employee_fields={
                "1": {"supervisorEId": supervisor_id},
                supervisor_id: {"displayName": "Sup", "workEmail": supervisor_email},
            },
        )

    as_of = date(2026, 8, 19)
    sync_input_1, _ = build_sync_input(make_client("2", "old.sup@example.com"), db_session, as_of=as_of)
    emp = next(r for r in sync_input_1.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp["manager_email"] == "old.sup@example.com"

    sync_input_2, _ = build_sync_input(make_client("3", "new.sup@example.com"), db_session, as_of=as_of)
    emp2 = next(r for r in sync_input_2.employee_rows if r["bamboo_employee_id"] == "1")
    assert emp2["manager_email"] == "new.sup@example.com"
