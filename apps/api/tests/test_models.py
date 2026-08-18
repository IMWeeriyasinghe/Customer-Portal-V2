import uuid
from datetime import UTC, date, datetime

from app.models import (
    Client,
    Employee,
    EmployeeClientAssignment,
    LeaveBalanceSnapshot,
    LeaveType,
    User,
    UserClientAssignment,
)
from app.models.assignment import CLIENT_USER


def test_can_create_full_relationship_graph(db_session):
    user = User(email="alice@example.com", email_normalized="alice@example.com", display_name="Alice")
    client = Client(name="Acme Corp", name_normalized="acmecorp", source_key="acme-001")
    employee = Employee(bamboo_employee_id="1001", first_name="Bob", last_name="Builder")
    leave_type = LeaveType(bamboo_type_id="88", name="Leave", units="hours")

    db_session.add_all([user, client, employee, leave_type])
    db_session.flush()

    assignment = UserClientAssignment(user_id=user.id, client_id=client.id, assignment_type=CLIENT_USER)
    eca = EmployeeClientAssignment(
        employee_id=employee.id,
        client_id=client.id,
        source_key="clientdetail:1001:acme-001",
        status="CURRENT",
        start_date=date(2025, 1, 1),
    )
    snapshot = LeaveBalanceSnapshot(
        employee_id=employee.id,
        client_id=client.id,
        leave_type_id=leave_type.id,
        as_of_date=datetime.now(UTC).date(),
        balance=40.5,
        used_year_to_date=8,
        units="hours",
        retrieved_at=datetime.now(UTC),
    )

    db_session.add_all([assignment, eca, snapshot])
    db_session.commit()

    assert isinstance(user.id, uuid.UUID)
    assert assignment.status == "ACTIVE"
    assert eca.status == "CURRENT"
    assert snapshot.balance == 40.5


def test_employee_client_assignment_source_key_is_unique(db_session):
    employee = Employee(bamboo_employee_id="2002", first_name="Jane")
    client = Client(name="Beta LLC", name_normalized="betallc")
    db_session.add_all([employee, client])
    db_session.flush()

    db_session.add(
        EmployeeClientAssignment(
            employee_id=employee.id, client_id=client.id, source_key="dup-key", status="CURRENT"
        )
    )
    db_session.commit()

    db_session.add(
        EmployeeClientAssignment(
            employee_id=employee.id, client_id=client.id, source_key="dup-key", status="CURRENT"
        )
    )
    from sqlalchemy.exc import IntegrityError

    try:
        db_session.commit()
        raise AssertionError("expected a uniqueness violation on duplicate source_key")
    except IntegrityError:
        db_session.rollback()
