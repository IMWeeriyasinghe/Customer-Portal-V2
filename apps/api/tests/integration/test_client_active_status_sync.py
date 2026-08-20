"""
UAT BambooHR Client Status correction - client active/inactive
derivation (fixture-based, no live BambooHR dependency, matching
tests/integration/test_sync.py's pattern).

Business rule (verbatim from the owner): "A client is active when at
least one active BambooHR employee has a valid current Client Details
assignment to that client." A client never disappears when it becomes
inactive - it stays in the database, is_active flips to False.
"""
from datetime import date

from app.models.client import Client
from app.models.employee import Employee
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync


def _assignment_input(*, employee_id: str, employee_status: str = "Active", client_key: str = "acme") -> SyncInput:
    return SyncInput(
        client_rows=[{"name": "Acme", "source_key": client_key}],
        employee_rows=[{"bamboo_employee_id": employee_id, "display_name": "Employee", "status": employee_status}],
        assignment_rows=[
            {
                "employee_bamboo_id": employee_id,
                "client_source_key": client_key,
                "source_key": f"clientdetail:{employee_id}:{client_key}",
            }
        ],
        as_of=date(2026, 8, 20),
    )


def test_client_with_one_active_assignment_is_active(db_session):
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is True


def test_newly_discovered_client_with_a_qualifying_assignment_is_active(db_session):
    sync_run = run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is True
    assert sync_run.step_results["client_active_status"]["newly_discovered"] == 1


def test_client_becomes_inactive_once_its_only_qualifying_assignment_closes(db_session):
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    # Second run: employee e1 no longer has any Client Details row at all -
    # the assignment closes, and the client should now be inactive.
    no_assignment_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[{"bamboo_employee_id": "e1", "display_name": "Employee", "status": "Active"}],
        assignment_rows=[],
        as_of=date(2026, 8, 20),
    )
    sync_run = run_full_sync(db_session, no_assignment_input, mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is False
    assert sync_run.step_results["client_active_status"]["newly_inactive"] == 1

    # Never physically deleted - the row remains for history/reporting.
    assert db_session.query(Client).filter_by(source_key="acme").count() == 1


def test_client_reactivates_when_a_new_qualifying_assignment_appears(db_session):
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)
    run_full_sync(
        db_session,
        SyncInput(
            client_rows=[{"name": "Acme", "source_key": "acme"}],
            employee_rows=[{"bamboo_employee_id": "e1", "display_name": "Employee", "status": "Active"}],
            assignment_rows=[],
            as_of=date(2026, 8, 20),
        ),
        mode=MODE_LIVE,
    )
    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is False

    sync_run = run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is True
    assert sync_run.step_results["client_active_status"]["reactivated"] == 1


def test_client_stays_active_while_at_least_one_of_its_assignments_remains(db_session):
    """A client with multiple qualifying assignments stays active as long as at least one remains."""
    two_employee_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[
            {"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"},
            {"bamboo_employee_id": "e2", "display_name": "Employee Two", "status": "Active"},
        ],
        assignment_rows=[
            {"employee_bamboo_id": "e1", "client_source_key": "acme", "source_key": "cd:e1:acme"},
            {"employee_bamboo_id": "e2", "client_source_key": "acme", "source_key": "cd:e2:acme"},
        ],
        as_of=date(2026, 8, 20),
    )
    run_full_sync(db_session, two_employee_input, mode=MODE_LIVE)

    # e2's assignment closes but e1's remains - client stays active.
    one_left_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[
            {"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"},
            {"bamboo_employee_id": "e2", "display_name": "Employee Two", "status": "Active"},
        ],
        assignment_rows=[{"employee_bamboo_id": "e1", "client_source_key": "acme", "source_key": "cd:e1:acme"}],
        as_of=date(2026, 8, 20),
    )
    sync_run = run_full_sync(db_session, one_left_input, mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is True
    assert sync_run.step_results["client_active_status"]["newly_inactive"] == 0


def test_an_inactive_employees_assignment_alone_does_not_keep_a_client_active(db_session):
    """
    The employee holding the Client Details row must themselves be
    Active. e1's row is deliberately still present with status
    "Inactive" (rather than simply omitted) to exercise the
    orchestrator's own defense-in-depth: active_employee_bamboo_ids is
    derived by actual status, never by mere presence in employee_rows
    (see run_full_sync's active_employee_bamboo_ids computation) - a
    non-Active row can never be misread as "still active" even if a
    caller leaves it in the list. A second, unrelated active employee
    (e2) keeps this run's confirmed-active population non-empty, so
    RECONCILE_GUARD_RATIO's "suspiciously empty response" safety guard
    doesn't itself suppress reconciliation.
    """
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    # e1 becomes Inactive but BambooHR still reports the old Client
    # Details row (stale data) - the client must not be considered
    # active on the strength of an inactive employee's assignment.
    inactive_employee_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[
            {"bamboo_employee_id": "e1", "display_name": "Employee", "status": "Inactive"},
            {"bamboo_employee_id": "e2", "display_name": "Other Employee", "status": "Active"},
        ],
        assignment_rows=[{"employee_bamboo_id": "e1", "client_source_key": "acme", "source_key": "cd:e1:acme"}],
        as_of=date(2026, 8, 20),
    )
    sync_run = run_full_sync(db_session, inactive_employee_input, mode=MODE_LIVE)

    assert sync_run.step_results["reconciliation"]["status"] == "applied"
    e1 = db_session.query(Employee).filter_by(bamboo_employee_id="e1").one()
    assert e1.status == "Inactive"

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is False
    assert sync_run.step_results["client_active_status"]["newly_inactive"] == 1


def test_partial_fetch_failure_never_deactivates_a_client(db_session):
    """
    Safety gate: if any employee's Client Details fetch failed this run,
    deactivation must be suppressed entirely - a partial/incomplete
    response must never be read as "this client lost its only employee."
    """
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    partial_failure_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[{"bamboo_employee_id": "e1", "display_name": "Employee", "status": "Active"}],
        assignment_rows=[],
        fetch_failed_employee_bamboo_ids={"e1"},
        as_of=date(2026, 8, 20),
    )
    sync_run = run_full_sync(db_session, partial_failure_input, mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    # The employee's fetch failure means sync_employee_client_assignments_stage
    # itself never closes e1's existing CURRENT assignment (its own safety
    # gate - FLOW.md §10), so the client still genuinely qualifies as
    # active this run; the assignment never goes stale in the first place,
    # so there is nothing for the deactivation-suppression gate to catch.
    assert client.is_active is True  # never flipped despite zero rows this run
    assert sync_run.step_results["client_active_status"]["status"] == "applied_deactivation_suppressed"
    assert sync_run.step_results["client_active_status"]["newly_inactive"] == 0


def test_partial_fetch_failure_suppresses_deactivation_even_for_an_unrelated_employees_client(db_session):
    """
    A stronger case for the same safety gate: the client's only
    qualifying assignment belongs to a *different* employee than the one
    whose fetch failed, and that assignment genuinely closes this run
    (its owner reports zero Client Details rows and did not fail) - so
    the client would ordinarily go inactive. But because some other
    employee's fetch failed this run, the whole run is untrustworthy for
    deactivation purposes, and the client must be left active/unresolved
    rather than flipped.
    """
    two_employee_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[
            {"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"},
            {"bamboo_employee_id": "e2", "display_name": "Employee Two", "status": "Active"},
        ],
        assignment_rows=[{"employee_bamboo_id": "e1", "client_source_key": "acme", "source_key": "cd:e1:acme"}],
        as_of=date(2026, 8, 20),
    )
    run_full_sync(db_session, two_employee_input, mode=MODE_LIVE)

    # e1 (the client's only qualifying employee) now reports zero rows and
    # did NOT fail - its assignment genuinely closes. But e2's fetch
    # failed this run, so the run as a whole is incomplete.
    incomplete_run_input = SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}],
        employee_rows=[
            {"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"},
            {"bamboo_employee_id": "e2", "display_name": "Employee Two", "status": "Active"},
        ],
        assignment_rows=[],
        fetch_failed_employee_bamboo_ids={"e2"},
        as_of=date(2026, 8, 20),
    )
    sync_run = run_full_sync(db_session, incomplete_run_input, mode=MODE_LIVE)

    client = db_session.query(Client).filter_by(source_key="acme").one()
    assert client.is_active is True  # never deactivated on an incomplete run
    assert sync_run.step_results["client_active_status"]["status"] == "applied_deactivation_suppressed"
    assert sync_run.step_results["client_active_status"]["unresolved"] == 1
    assert sync_run.step_results["client_active_status"]["newly_inactive"] == 0


def test_repeated_sync_with_unchanged_state_reports_unchanged_not_a_transition(db_session):
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)
    sync_run = run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)

    counts = sync_run.step_results["client_active_status"]
    assert counts["newly_discovered"] == 0
    assert counts["reactivated"] == 0
    assert counts["unchanged"] == 1


def test_client_row_is_never_physically_deleted_when_it_goes_inactive(db_session):
    run_full_sync(db_session, _assignment_input(employee_id="e1"), mode=MODE_LIVE)
    run_full_sync(
        db_session,
        SyncInput(
            client_rows=[{"name": "Acme", "source_key": "acme"}],
            employee_rows=[{"bamboo_employee_id": "e1", "display_name": "Employee", "status": "Active"}],
            assignment_rows=[],
            as_of=date(2026, 8, 20),
        ),
        mode=MODE_LIVE,
    )

    assert db_session.query(Client).filter_by(source_key="acme").count() == 1
    assert db_session.query(Employee).filter_by(bamboo_employee_id="e1").count() == 1
