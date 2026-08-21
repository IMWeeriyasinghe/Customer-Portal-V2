"""
UAT BambooHR Client Status/Manager correction - normalized multiple-
Client-Manager-per-client sync integration tests (fixture-based, no live
BambooHR dependency, matching tests/integration/test_sync.py's pattern).
"""
from datetime import date

from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync


def _base_input(assignment_rows: list[dict]) -> SyncInput:
    return SyncInput(
        client_rows=[{"name": "360 Global", "source_key": "360-global"}],
        employee_rows=[
            {"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"},
            {"bamboo_employee_id": "e2", "display_name": "Employee Two", "status": "Active"},
        ],
        assignment_rows=assignment_rows,
        as_of=date(2026, 8, 20),
    )


def test_one_client_has_two_separate_managers(db_session):
    """A client such as '360 Global' may have both Johnson and Bailey as separate managers."""
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Johnson",
                "client_manager_email": "johnson@360global.example",
            },
            {
                "employee_bamboo_id": "e2",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e2:360global",
                "client_details_row_id": "row-2",
                "client_manager_name": "Bailey",
                "client_manager_email": "bailey@360global.example",
            },
        ]
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    managers = db_session.query(ClientManager).all()
    names = {m.manager_name for m in managers}
    assert names == {"Johnson", "Bailey"}
    assert len(managers) == 2


def test_repeated_sync_does_not_duplicate_the_same_manager(db_session):
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Johnson",
                "client_manager_email": "johnson@360global.example",
            },
        ]
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert db_session.query(ClientManager).filter_by(manager_email="johnson@360global.example").count() == 1


def test_same_manager_applies_to_two_employees_at_the_same_client(db_session):
    """One manager can relate to multiple employee-client assignments."""
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Johnson",
                "client_manager_email": "johnson@360global.example",
            },
            {
                "employee_bamboo_id": "e2",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e2:360global",
                "client_details_row_id": "row-2",
                "client_manager_name": "Johnson",
                "client_manager_email": "johnson@360global.example",
            },
        ]
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    johnson = db_session.query(ClientManager).filter_by(manager_email="johnson@360global.example").one()
    links = (
        db_session.query(EmployeeClientAssignmentManager)
        .filter_by(client_manager_id=johnson.id, is_current=True)
        .all()
    )
    assert len(links) == 2


def test_employee_with_two_clients_has_a_different_manager_for_each(db_session):
    sync_input = SyncInput(
        client_rows=[
            {"name": "Client A", "source_key": "client-a"},
            {"name": "Client B", "source_key": "client-b"},
        ],
        employee_rows=[{"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"}],
        assignment_rows=[
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "client-a",
                "source_key": "clientdetail:e1:a",
                "client_details_row_id": "row-a",
                "client_manager_name": "Manager A",
                "client_manager_email": "manager.a@example.com",
            },
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "client-b",
                "source_key": "clientdetail:e1:b",
                "client_details_row_id": "row-b",
                "client_manager_name": "Manager B",
                "client_manager_email": "manager.b@example.com",
            },
        ],
        as_of=date(2026, 8, 20),
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    employee = db_session.query(Employee).filter_by(bamboo_employee_id="e1").one()
    links = (
        db_session.query(EmployeeClientAssignmentManager)
        .join(EmployeeClientAssignment)
        .filter(
            EmployeeClientAssignment.employee_id == employee.id,
            EmployeeClientAssignmentManager.is_current.is_(True),
        )
        .all()
    )
    manager_emails = {db_session.get(ClientManager, link.client_manager_id).manager_email for link in links}
    assert manager_emails == {"manager.a@example.com", "manager.b@example.com"}


def test_missing_manager_email_does_not_merge_two_different_people(db_session):
    """No email available - each Client Details row gets its own manager, never merged by name."""
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Same Name",
                "client_manager_email": "",
            },
            {
                "employee_bamboo_id": "e2",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e2:360global",
                "client_details_row_id": "row-2",
                "client_manager_name": "Same Name",
                "client_manager_email": "",
            },
        ]
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    managers = db_session.query(ClientManager).filter_by(manager_name="Same Name").all()
    assert len(managers) == 2  # never merged just because the names match


def test_no_manager_data_creates_no_client_manager_row(db_session):
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
            },
        ]
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert db_session.query(ClientManager).count() == 0


def test_manager_no_longer_present_is_closed_not_deleted(db_session):
    with_manager = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Johnson",
                "client_manager_email": "johnson@360global.example",
            },
        ]
    )
    run_full_sync(db_session, with_manager, mode=MODE_LIVE)

    without_manager = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
            },
        ]
    )
    run_full_sync(db_session, without_manager, mode=MODE_LIVE)

    johnson = db_session.query(ClientManager).filter_by(manager_email="johnson@360global.example").one()
    assert johnson is not None  # never deleted
    link = db_session.query(EmployeeClientAssignmentManager).filter_by(client_manager_id=johnson.id).one()
    assert link.is_current is False  # closed, not deleted
    # The ClientManager row itself is also reconciled - no longer
    # reported by the authoritative source, so is_active flips False
    # (never physically deleted).
    assert johnson.is_active is False


def test_comma_separated_emails_in_one_row_create_two_manager_rows(db_session):
    """One BambooHR Client Details row's own manager_email field can
    itself carry more than one address (Task 3's multi-value parsing)."""
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Johnson, Bailey",
                "client_manager_email": "johnson@360global.example, bailey@360global.example",
            },
        ]
    )

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    managers = db_session.query(ClientManager).all()
    emails = {m.manager_email for m in managers}
    assert emails == {"johnson@360global.example", "bailey@360global.example"}
    by_email = {m.manager_email: m for m in managers}
    assert by_email["johnson@360global.example"].manager_name == "Johnson"
    assert by_email["bailey@360global.example"].manager_name == "Bailey"
    assert result.step_results["employee_client_assignments"]["client_managers_from_multi_value_fields"] == 2

    # Both managers are linked to the one assignment.
    assignment = db_session.query(EmployeeClientAssignment).filter_by(source_key="clientdetail:e1:360global").one()
    links = (
        db_session.query(EmployeeClientAssignmentManager)
        .filter_by(employee_client_assignment_id=assignment.id, is_current=True)
        .all()
    )
    assert len(links) == 2


def test_mismatched_name_and_email_counts_never_cross_wire_and_are_reported(db_session):
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_name": "Johnson",
                "client_manager_email": "a@360global.example, b@360global.example",
            },
        ]
    )

    result = run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    managers = db_session.query(ClientManager).all()
    assert len(managers) == 2
    assert all(m.manager_name == "" for m in managers)
    assert result.step_results["employee_client_assignments"]["ambiguous_manager_source_rows"] == 1


def test_repeated_sync_of_a_multi_value_field_stays_idempotent(db_session):
    sync_input = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_email": "a@360global.example, b@360global.example",
            },
        ]
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    assert db_session.query(ClientManager).count() == 2


def test_a_reappearing_manager_reactivates_rather_than_duplicating(db_session):
    with_manager = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
                "client_details_row_id": "row-1",
                "client_manager_email": "johnson@360global.example",
            },
        ]
    )
    run_full_sync(db_session, with_manager, mode=MODE_LIVE)

    without_manager = _base_input(
        [
            {
                "employee_bamboo_id": "e1",
                "client_source_key": "360-global",
                "source_key": "clientdetail:e1:360global",
            }
        ]
    )
    run_full_sync(db_session, without_manager, mode=MODE_LIVE)

    johnson = db_session.query(ClientManager).filter_by(manager_email="johnson@360global.example").one()
    assert johnson.is_active is False

    # Manager reappears in a later sync - reactivated, not duplicated.
    run_full_sync(db_session, with_manager, mode=MODE_LIVE)

    assert db_session.query(ClientManager).filter_by(manager_email="johnson@360global.example").count() == 1
    johnson_again = db_session.query(ClientManager).filter_by(manager_email="johnson@360global.example").one()
    assert johnson_again.is_active is True
