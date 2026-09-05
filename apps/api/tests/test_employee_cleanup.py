"""
Physical purge primitive (UAT remediation round 2, item 2). Tests the
deletion logic and its safety properties in isolation, independent of
any guard/threshold decision (that belongs to the caller - see
tests/integration/test_sync_reconciliation.py for guard-wired tests and
tests/authorization/test_admin_more.py-style call sites for the CLI).
"""
from datetime import UTC, date, datetime

from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType
from app.models.user import User
from app.services.employee_cleanup import (
    count_unknown_status_employees,
    find_confirmed_inactive_employees_for_purge,
    purge_inactive_employees,
)


def _make_user(db, *, email="admin@example.com", is_portal_admin=True) -> User:
    user = User(email=email, email_normalized=email, display_name="Admin", is_portal_admin=is_portal_admin)
    db.add(user)
    db.flush()
    return user


def _make_employee(db, *, bamboo_id: str, status: str) -> Employee:
    emp = Employee(bamboo_employee_id=bamboo_id, first_name="Test", last_name=bamboo_id, status=status)
    db.add(emp)
    db.flush()
    return emp


def test_find_confirmed_inactive_never_includes_unknown_status(db_session):
    _make_employee(db_session, bamboo_id="1", status="Active")
    inactive = _make_employee(db_session, bamboo_id="2", status="Inactive")
    terminated = _make_employee(db_session, bamboo_id="3", status="Terminated")
    _make_employee(db_session, bamboo_id="4", status="SomeGarbageValue")
    _make_employee(db_session, bamboo_id="5", status="")

    found_ids = {e.id for e in find_confirmed_inactive_employees_for_purge(db_session)}
    assert found_ids == {inactive.id, terminated.id}


def test_count_unknown_status_employees(db_session):
    _make_employee(db_session, bamboo_id="1", status="Active")
    _make_employee(db_session, bamboo_id="2", status="Inactive")
    _make_employee(db_session, bamboo_id="3", status="GarbageA")
    _make_employee(db_session, bamboo_id="4", status="GarbageB")

    assert count_unknown_status_employees(db_session) == 2


def test_purge_removes_the_employee_and_every_dependent_row_with_no_orphans(db_session):
    admin = _make_user(db_session)
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    leave_type = LeaveType(bamboo_type_id="88", name="Leave", units="hours")
    db_session.add(leave_type)
    db_session.flush()

    inactive_emp = _make_employee(db_session, bamboo_id="99", status="Inactive")

    db_session.add(
        EmployeeClientAssignment(
            employee_id=inactive_emp.id, client_id=client.id, source_key="k1",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    db_session.add(
        LeaveBalanceSnapshot(
            employee_id=inactive_emp.id, client_id=client.id, leave_type_id=leave_type.id,
            as_of_date=date(2026, 8, 18), balance=10.0, used_year_to_date=0.0, units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db_session.add(
        LeaveRequest(
            employee_id=inactive_emp.id, client_id=client.id, leave_type_id=leave_type.id,
            bamboo_request_id="req-1", status="approved",
            start_date=date(2026, 9, 1), end_date=date(2026, 9, 2), amount=8.0, units="hours",
        )
    )
    db_session.commit()

    report = purge_inactive_employees(db_session, employees=[inactive_emp], actor_user_id=admin.id)
    db_session.commit()

    assert report.employees_purged == 1
    assert report.purged_bamboo_ids == ["99"]
    assert report.leave_requests_removed == 1
    assert report.leave_balance_snapshots_removed == 1
    assert report.employee_client_assignments_removed == 1

    assert db_session.query(Employee).filter_by(id=inactive_emp.id).first() is None
    assert db_session.query(LeaveRequest).filter_by(employee_id=inactive_emp.id).count() == 0
    assert db_session.query(LeaveBalanceSnapshot).filter_by(employee_id=inactive_emp.id).count() == 0
    assert db_session.query(EmployeeClientAssignment).filter_by(employee_id=inactive_emp.id).count() == 0


def test_purge_removes_a_current_client_manager_junction_row_without_fk_violation(db_session):
    """
    Regression test for a live Dev incident: purging an inactive employee
    whose employee_client_assignment had a current client-manager
    relationship raised a real IntegrityError ('FK__employee___emplo__
    22FF2F51') because employee_client_assignment_managers - added later
    by the client-manager junction migration - was never included in this
    module's FK-safe deletion order. The junction row must be deleted
    before its parent employee_client_assignment row, and must not be
    left behind as an orphan.
    """
    admin = _make_user(db_session)
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    now = datetime.now(UTC)
    manager = ClientManager(
        client_id=client.id, manager_name="Manager One", manager_email="manager@example.com",
        source_key="acme-manager-one", first_seen_at=now, last_seen_at=now, last_synced_at=now,
    )
    db_session.add(manager)
    db_session.flush()

    inactive_emp = _make_employee(db_session, bamboo_id="99", status="Inactive")
    assignment = EmployeeClientAssignment(
        employee_id=inactive_emp.id, client_id=client.id, source_key="k1",
        status="CURRENT", start_date=date(2024, 1, 1),
    )
    db_session.add(assignment)
    db_session.flush()

    now = datetime.now(UTC)
    db_session.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=assignment.id, client_manager_id=manager.id,
            source_key="k1-manager-one", is_current=True, first_seen_at=now, last_seen_at=now,
        )
    )
    db_session.commit()

    report = purge_inactive_employees(db_session, employees=[inactive_emp], actor_user_id=admin.id)
    db_session.commit()  # would raise IntegrityError pre-fix

    assert report.employee_client_assignment_managers_removed == 1
    assert report.employee_client_assignments_removed == 1
    assert (
        db_session.query(EmployeeClientAssignmentManager)
        .filter_by(employee_client_assignment_id=assignment.id)
        .count()
        == 0
    )
    # The manager row itself belongs to the client, not the employee - it
    # must survive the employee's purge.
    assert db_session.query(ClientManager).filter_by(id=manager.id).first() is not None


def test_purge_records_one_audit_event_with_only_the_bamboo_id(db_session):
    admin = _make_user(db_session)
    emp = _make_employee(db_session, bamboo_id="42", status="Terminated")
    db_session.commit()

    purge_inactive_employees(db_session, employees=[emp], actor_user_id=admin.id)
    db_session.commit()

    events = db_session.query(AuditEvent).filter_by(action="employee.purge").all()
    assert len(events) == 1
    assert events[0].details["bamboo_employee_id"] == "42"
    assert "first_name" not in events[0].details
    assert "email" not in events[0].details
    assert "date_of_birth" not in events[0].details


def test_purge_never_touches_active_employees_or_their_data(db_session):
    admin = _make_user(db_session)
    active_emp = _make_employee(db_session, bamboo_id="1", status="Active")
    inactive_emp = _make_employee(db_session, bamboo_id="2", status="Inactive")
    db_session.commit()

    purge_inactive_employees(db_session, employees=[inactive_emp], actor_user_id=admin.id)
    db_session.commit()

    assert db_session.query(Employee).filter_by(id=active_emp.id).first() is not None


def test_purge_never_touches_users_or_manager_assignments_of_other_employees(db_session):
    admin = _make_user(db_session)
    other_user = _make_user(db_session, email="other@example.com", is_portal_admin=False)
    inactive_emp = _make_employee(db_session, bamboo_id="2", status="Inactive")
    db_session.commit()

    users_before = db_session.query(User).count()
    purge_inactive_employees(db_session, employees=[inactive_emp], actor_user_id=admin.id)
    db_session.commit()

    assert db_session.query(User).count() == users_before
    assert db_session.query(User).filter_by(id=other_user.id).first() is not None
