"""
UAT Phase 5 - Client Manager access derived from a normalized-email match
against BambooHR-sourced Client Manager relationships (app/models/
client_manager.py), server-side, in compute_scope() itself.

Reconciliation with the earlier "no auto-grant" design decision
(docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md §6): this narrows an
ALREADY admin-approved CLIENT_MANAGER relationship's visible employees
using BambooHR evidence - it never creates the UserClientAssignment
relationship itself. A user with no approved relationship for a client
gets nothing from this mechanism, no matter what their email matches in
client_managers.
"""
from datetime import date

from app.models.assignment import CLIENT_MANAGER, TEAM_SCOPED, UserClientAssignment
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User
from app.services.scope import compute_scope


def _client_manager_row(db, *, client_id, employee_client_assignment_id, email, name="Manager"):
    now = date(2026, 8, 20)
    manager = ClientManager(
        client_id=client_id,
        manager_name=name,
        manager_email=email,
        manager_email_normalized=email.lower(),
        source="BAMBOO_HR",
        source_key=f"bamboohr:client:{client_id}:manager:{email.lower()}",
        is_active=True,
        first_seen_at=now,
        last_seen_at=now,
        last_synced_at=now,
    )
    db.add(manager)
    db.flush()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=employee_client_assignment_id,
            client_manager_id=manager.id,
            source="BAMBOO_HR",
            source_key=f"{employee_client_assignment_id}:{manager.id}",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.flush()
    return manager


def test_team_scoped_manager_sees_employees_matched_by_their_own_bamboo_client_manager_email(db_session):
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    manager_user = User(email="mgr@example.com", email_normalized="mgr@example.com")
    db_session.add(manager_user)
    db_session.flush()

    assignment = UserClientAssignment(
        user_id=manager_user.id, client_id=client.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    db_session.add(assignment)
    db_session.flush()

    employee = Employee(bamboo_employee_id="1", display_name="Employee One")
    db_session.add(employee)
    db_session.flush()

    eca = EmployeeClientAssignment(employee_id=employee.id, client_id=client.id, source_key="k1", status="CURRENT")
    db_session.add(eca)
    db_session.flush()

    _client_manager_row(
        db_session, client_id=client.id, employee_client_assignment_id=eca.id, email="mgr@example.com"
    )

    scope = compute_scope(db_session, manager_user)

    assert employee.id in scope.visible_employee_ids
    assert client.id in scope.visible_client_ids


def test_team_scoped_manager_does_not_see_employees_matched_to_a_different_email(db_session):
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    manager_user = User(email="mgr@example.com", email_normalized="mgr@example.com")
    db_session.add(manager_user)
    db_session.flush()

    assignment = UserClientAssignment(
        user_id=manager_user.id, client_id=client.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    db_session.add(assignment)
    db_session.flush()

    employee = Employee(bamboo_employee_id="1", display_name="Employee One")
    db_session.add(employee)
    db_session.flush()
    eca = EmployeeClientAssignment(employee_id=employee.id, client_id=client.id, source_key="k1", status="CURRENT")
    db_session.add(eca)
    db_session.flush()

    _client_manager_row(
        db_session, client_id=client.id, employee_client_assignment_id=eca.id, email="someone.else@example.com"
    )

    scope = compute_scope(db_session, manager_user)

    assert employee.id not in scope.visible_employee_ids


def test_bamboo_client_manager_email_match_never_crosses_into_a_different_client(db_session):
    """Email is Client Manager on Client B too, but the caller only has an approved relationship for Client A."""
    client_a = Client(name="Acme", name_normalized="acme", source_key="acme")
    client_b = Client(name="Beta", name_normalized="beta", source_key="beta")
    db_session.add_all([client_a, client_b])
    db_session.flush()

    manager_user = User(email="mgr@example.com", email_normalized="mgr@example.com")
    db_session.add(manager_user)
    db_session.flush()

    assignment = UserClientAssignment(
        user_id=manager_user.id, client_id=client_a.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    db_session.add(assignment)
    db_session.flush()

    emp_a = Employee(bamboo_employee_id="1", display_name="Employee A")
    emp_b = Employee(bamboo_employee_id="2", display_name="Employee B")
    db_session.add_all([emp_a, emp_b])
    db_session.flush()

    eca_a = EmployeeClientAssignment(
        employee_id=emp_a.id, client_id=client_a.id, source_key="ka", status="CURRENT"
    )
    eca_b = EmployeeClientAssignment(
        employee_id=emp_b.id, client_id=client_b.id, source_key="kb", status="CURRENT"
    )
    db_session.add_all([eca_a, eca_b])
    db_session.flush()

    _client_manager_row(
        db_session, client_id=client_a.id, employee_client_assignment_id=eca_a.id, email="mgr@example.com"
    )
    _client_manager_row(
        db_session, client_id=client_b.id, employee_client_assignment_id=eca_b.id, email="mgr@example.com"
    )

    scope = compute_scope(db_session, manager_user)

    assert emp_a.id in scope.visible_employee_ids
    assert emp_b.id not in scope.visible_employee_ids  # no approved relationship for Client B
    assert client_b.id not in scope.visible_client_ids


def test_bamboo_client_manager_match_alone_never_grants_access_without_an_approved_relationship(db_session):
    """The user's email matches a client_managers row, but they hold no UserClientAssignment at all."""
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    matching_user = User(email="mgr@example.com", email_normalized="mgr@example.com")
    db_session.add(matching_user)
    db_session.flush()

    employee = Employee(bamboo_employee_id="1", display_name="Employee One")
    db_session.add(employee)
    db_session.flush()
    eca = EmployeeClientAssignment(employee_id=employee.id, client_id=client.id, source_key="k1", status="CURRENT")
    db_session.add(eca)
    db_session.flush()

    _client_manager_row(
        db_session, client_id=client.id, employee_client_assignment_id=eca.id, email="mgr@example.com"
    )

    scope = compute_scope(db_session, matching_user)

    assert scope.visible_employee_ids == set()
    assert scope.visible_client_ids == set()


def test_bamboo_client_manager_relationship_never_grants_diji_bp_visibility(db_session):
    """A Client Manager relationship (even Bamboo-derived) never implies Diji BP employee visibility."""
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    manager_user = User(email="mgr@example.com", email_normalized="mgr@example.com")
    db_session.add(manager_user)
    db_session.flush()

    assignment = UserClientAssignment(
        user_id=manager_user.id, client_id=client.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    db_session.add(assignment)
    db_session.flush()

    scoped_employee = Employee(bamboo_employee_id="1", display_name="Scoped Employee")
    other_employee = Employee(bamboo_employee_id="2", display_name="Unrelated Employee")
    db_session.add_all([scoped_employee, other_employee])
    db_session.flush()

    eca = EmployeeClientAssignment(
        employee_id=scoped_employee.id, client_id=client.id, source_key="k1", status="CURRENT"
    )
    db_session.add(eca)
    db_session.flush()
    _client_manager_row(
        db_session, client_id=client.id, employee_client_assignment_id=eca.id, email="mgr@example.com"
    )

    scope = compute_scope(db_session, manager_user)

    # Only the specific in-scope assignment's employee is visible - never
    # a blanket employee-directory-wide grant from the manager role.
    assert scope.visible_employee_ids == {scoped_employee.id}
    assert other_employee.id not in scope.visible_employee_ids


def test_stale_bamboo_client_manager_link_is_not_current_and_grants_no_visibility(db_session):
    client = Client(name="Acme", name_normalized="acme", source_key="acme")
    db_session.add(client)
    db_session.flush()

    manager_user = User(email="mgr@example.com", email_normalized="mgr@example.com")
    db_session.add(manager_user)
    db_session.flush()

    assignment = UserClientAssignment(
        user_id=manager_user.id, client_id=client.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    db_session.add(assignment)
    db_session.flush()

    employee = Employee(bamboo_employee_id="1", display_name="Employee One")
    db_session.add(employee)
    db_session.flush()
    eca = EmployeeClientAssignment(employee_id=employee.id, client_id=client.id, source_key="k1", status="CURRENT")
    db_session.add(eca)
    db_session.flush()

    manager = _client_manager_row(
        db_session, client_id=client.id, employee_client_assignment_id=eca.id, email="mgr@example.com"
    )
    link = (
        db_session.query(EmployeeClientAssignmentManager)
        .filter_by(client_manager_id=manager.id, employee_client_assignment_id=eca.id)
        .one()
    )
    link.is_current = False
    db_session.flush()

    scope = compute_scope(db_session, manager_user)

    assert employee.id not in scope.visible_employee_ids
