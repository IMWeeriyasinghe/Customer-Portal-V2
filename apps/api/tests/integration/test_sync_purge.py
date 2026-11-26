"""
Physical purge as the real, default behavior of a verified-complete sync
(UAT remediation round 2, item 2; corrected by the active-employees-only
requirement - docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md). Once roster
reconciliation applies (guards passed), every confirmed-inactive
(Inactive/Terminated) employee is physically removed in the same
transaction - never an Unknown-status employee, and never when
disabled/no-actor/reconciliation didn't apply.

A non-Active row can no longer appear in SyncInput.employee_rows at all
(sync_employees_stage now hard-skips anything that isn't the canonical
Active status - see test_active_only_employee_insertion.py for that
contract directly). So the only way an employee becomes confirmed-
inactive here is the same as "vanished from BambooHR": seed them as
Active in one run, then simply omit them from the next run's
employee_rows - reconcile_missing_employees_stage soft-deactivates them,
and purge_confirmed_inactive_employees_stage (this file's actual
subject) then runs against that real Inactive row.
"""
from datetime import date

from app.models.employee import Employee
from app.models.user import User
from app.services.employee_status import is_unknown_status
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, SyncInput, run_full_sync


def _make_admin(db) -> User:
    user = User(
        email="admin@example.com", email_normalized="admin@example.com",
        display_name="Admin", is_portal_admin=True,
    )
    db.add(user)
    db.flush()
    return user


def _employee_row(bamboo_id: str, name: str, status: str = "Active") -> dict:
    first, _, last = name.partition(" ")
    return {
        "bamboo_employee_id": bamboo_id, "first_name": first, "last_name": last,
        "display_name": name, "status": status,
    }


def _input_with_employees(employee_rows: list[dict], **overrides) -> SyncInput:
    defaults = dict(
        leave_type_rows=[{"bamboo_type_id": "88", "name": "Leave", "units": "hours"}],
        client_rows=[{"name": "Acme Corp", "source_key": "acme-corp"}],
        employee_rows=employee_rows,
        assignment_rows=[
            {
                "employee_bamboo_id": row["bamboo_employee_id"],
                "client_source_key": "acme-corp",
                "source_key": f"clientdetail:{row['bamboo_employee_id']}:acme-corp",
                "start_date": date(2024, 1, 15),
            }
            for row in employee_rows
        ],
        as_of=date(2026, 8, 18),
    )
    defaults.update(overrides)
    return SyncInput(**defaults)


def _four_employee_rows(statuses: dict[str, str] | None = None) -> list[dict]:
    statuses = statuses or {}
    names = {
        "1001": "Nadia Silva", "1002": "Tharindu Perera",
        "1003": "Priya Fernando", "1004": "Ruwan Jayasuriya",
    }
    return [_employee_row(bid, name, statuses.get(bid, "Active")) for bid, name in names.items()]


def _seed_active_roster_then_1004_vanishes(
    db_session, *, actor_user_id, physical_purge_enabled: bool
) -> SyncInput:
    """
    Run 1 seeds all four employees as Active. Returns the run-2 SyncInput
    with 1004 simply omitted from employee_rows - the only way a
    confirmed-inactive employee can arise under the active-employees-only
    contract (never by including a non-Active row directly).
    """
    run_1 = _input_with_employees(_four_employee_rows(), actor_user_id=actor_user_id)
    run_full_sync(db_session, run_1, mode=MODE_LIVE)
    remaining = [row for row in _four_employee_rows() if row["bamboo_employee_id"] != "1004"]
    return _input_with_employees(
        remaining, actor_user_id=actor_user_id, physical_purge_enabled=physical_purge_enabled
    )


def test_confirmed_inactive_employee_is_physically_purged_in_this_run(db_session):
    admin = _make_admin(db_session)
    db_session.commit()

    input_ = _seed_active_roster_then_1004_vanishes(
        db_session, actor_user_id=admin.id, physical_purge_enabled=True
    )
    result = run_full_sync(db_session, input_, mode=MODE_LIVE)

    assert result.step_results["purge"]["status"] == "applied"
    assert result.step_results["purge"]["purged"] == 1
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1004").first() is None
    # Everyone else remains untouched.
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1001").first() is not None


def test_unknown_status_employee_is_hidden_but_never_purged(db_session):
    """
    An Unknown-status Employee row can no longer arise through a sync at
    all (sync_employees_stage only ever inserts/updates confirmed-Active
    rows) - so this seeds one directly, simulating a row that predates
    this correction or was hand-created for investigation. Purge must
    still never touch it: is_unknown_status is deliberately never
    purge-eligible (app/services/employee_status.py) - an ambiguous
    status is a reason to keep the row for review, not a reason to guess
    it's safe to delete.
    """
    admin = _make_admin(db_session)
    unknown_emp = Employee(
        bamboo_employee_id="9999",
        first_name="Unknown",
        last_name="Status",
        status="SomeGarbageValue",
    )
    db_session.add(unknown_emp)
    db_session.commit()

    rows = _four_employee_rows()
    input_ = _input_with_employees(rows, actor_user_id=admin.id, physical_purge_enabled=True)
    result = run_full_sync(db_session, input_, mode=MODE_LIVE)

    assert result.step_results["purge"]["purged"] == 0
    assert result.step_results["purge"]["unknown_status_count"] == 1
    still_there = db_session.query(Employee).filter_by(bamboo_employee_id="9999").first()
    assert still_there is not None  # retained for investigation, not deleted
    assert is_unknown_status(still_there.status)


def test_purge_skipped_when_disabled_by_config(db_session):
    admin = _make_admin(db_session)
    db_session.commit()

    input_ = _seed_active_roster_then_1004_vanishes(
        db_session, actor_user_id=admin.id, physical_purge_enabled=False
    )
    result = run_full_sync(db_session, input_, mode=MODE_LIVE)

    assert result.step_results["purge"]["status"] == "skipped_disabled_by_config"
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1004").first() is not None


def test_purge_skipped_when_no_actor_available(db_session):
    admin = _make_admin(db_session)
    db_session.commit()

    input_ = _seed_active_roster_then_1004_vanishes(
        db_session, actor_user_id=admin.id, physical_purge_enabled=True
    )
    input_.actor_user_id = None
    result = run_full_sync(db_session, input_, mode=MODE_LIVE)

    assert result.step_results["purge"]["status"] == "skipped_no_actor"
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1004").first() is not None


def test_purge_skipped_when_reconciliation_did_not_apply(db_session):
    admin = _make_admin(db_session)
    db_session.commit()

    # Run 1: seed the roster.
    run_full_sync(db_session, _input_with_employees(_four_employee_rows(), actor_user_id=admin.id), mode=MODE_LIVE)

    # Run 2: a Terminated employee is present, but the roster fetch is
    # only 1 of 4 (guard trips) - purge must not run even though a
    # confirmed-inactive row genuinely exists.
    rows = [_employee_row("1001", "Nadia Silva", "Terminated")]
    input_ = _input_with_employees(rows, actor_user_id=admin.id, physical_purge_enabled=True)
    result = run_full_sync(db_session, input_, mode=MODE_LIVE)

    assert result.step_results["reconciliation"]["status"] == "skipped_guard_triggered"
    assert result.step_results["purge"]["status"] == "skipped_reconciliation_not_applied"
    assert db_session.query(Employee).filter_by(bamboo_employee_id="1001").first() is not None


def test_purge_is_skipped_and_reported_on_dry_run(db_session):
    admin = _make_admin(db_session)
    db_session.commit()

    rows = _four_employee_rows({"1004": "Terminated"})
    input_ = _input_with_employees(rows, actor_user_id=admin.id, physical_purge_enabled=True)
    result = run_full_sync(db_session, input_, mode=MODE_DRY_RUN)

    assert result.step_results["purge"]["status"] == "skipped_dry_run"
    assert db_session.query(Employee).count() == 0  # dry run persists nothing at all
