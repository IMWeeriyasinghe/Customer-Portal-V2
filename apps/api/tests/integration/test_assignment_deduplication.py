"""
Same-employee/same-client duplicate CURRENT assignment deduplication -
confirmed real BambooHR data quirk (found via direct dev-live.db
inspection): the same employee can have two distinct Client Details rows
for the identical client engagement (e.g. a superseded rate/date-range
entry BambooHR itself never closed). Same employee + DIFFERENT clients
(the legitimate multi-client case) must never be affected.
"""
from datetime import date

from app.models.employee import EmployeeClientAssignment
from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync


def _input(*, assignment_rows: list[dict], as_of=date(2026, 8, 20)) -> SyncInput:
    return SyncInput(
        client_rows=[{"name": "Acme", "source_key": "acme"}, {"name": "Beta", "source_key": "beta"}],
        employee_rows=[{"bamboo_employee_id": "e1", "display_name": "Employee One", "status": "Active"}],
        assignment_rows=assignment_rows,
        as_of=as_of,
    )


def _row(client_source_key: str, row_id: int) -> dict:
    return {
        "employee_bamboo_id": "e1",
        "client_source_key": client_source_key,
        "source_key": f"bamboohr:employee:e1:clientdetail:{row_id}",
    }


def _rows(*pairs: tuple[str, int]) -> list[dict]:
    return [_row(client_key, row_id) for client_key, row_id in pairs]


def test_two_bamboo_rows_for_the_same_employee_and_client_dedupe_to_one_current(db_session):
    sync_run = run_full_sync(
        db_session,
        _input(assignment_rows=_rows(("acme", 100), ("acme", 200))),
        mode=MODE_LIVE,
    )

    current = (
        db_session.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    assert len(current) == 1
    assert sync_run.step_results["employee_client_assignments"]["deduped_same_client_duplicates"] == 1

    closed = (
        db_session.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.status == "CLOSED")
        .all()
    )
    assert len(closed) == 1


def test_dedup_keeps_the_higher_trailing_row_id_deterministically(db_session):
    run_full_sync(
        db_session,
        _input(assignment_rows=_rows(("acme", 999), ("acme", 1))),
        mode=MODE_LIVE,
    )

    current = (
        db_session.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.status == "CURRENT")
        .one()
    )
    assert current.source_key == "bamboohr:employee:e1:clientdetail:999"


def test_different_clients_are_never_deduplicated(db_session):
    """The legitimate multi-client case - same employee, two distinct
    clients - must produce two CURRENT rows, never collapsed."""
    sync_run = run_full_sync(
        db_session,
        _input(assignment_rows=_rows(("acme", 1), ("beta", 2))),
        mode=MODE_LIVE,
    )

    current = (
        db_session.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    assert len(current) == 2
    assert sync_run.step_results["employee_client_assignments"]["deduped_same_client_duplicates"] == 0
    assert sync_run.step_results["employee_client_assignments"]["multi_client_employees"] == 1


def test_two_duplicate_rows_for_one_client_is_not_counted_as_multi_client(db_session):
    sync_run = run_full_sync(
        db_session,
        _input(assignment_rows=_rows(("acme", 100), ("acme", 200))),
        mode=MODE_LIVE,
    )
    assert sync_run.step_results["employee_client_assignments"]["multi_client_employees"] == 0


def test_dedup_is_idempotent_across_repeated_syncs(db_session):
    """The resulting STATE is stable across repeated syncs - the same
    winning row stays CURRENT every time, and no third/duplicate row is
    ever created - even though BambooHR itself keeps reporting both
    source rows every run (a real, ongoing data quirk), so the dedup
    counter is legitimately nonzero again each run rather than the
    dedup being 'remembered' across syncs."""
    inp = _input(assignment_rows=_rows(("acme", 100), ("acme", 200)))
    run_full_sync(db_session, inp, mode=MODE_LIVE)
    second_run = run_full_sync(db_session, inp, mode=MODE_LIVE)

    all_rows = db_session.query(EmployeeClientAssignment).all()
    assert len(all_rows) == 2  # never a third/duplicate row created

    current = [r for r in all_rows if r.status == "CURRENT"]
    assert len(current) == 1
    assert current[0].source_key == "bamboohr:employee:e1:clientdetail:200"
    assert second_run.step_results["employee_client_assignments"]["deduped_same_client_duplicates"] == 1
