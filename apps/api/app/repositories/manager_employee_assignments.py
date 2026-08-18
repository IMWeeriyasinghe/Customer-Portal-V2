import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.assignment import STATUS_ACTIVE, STATUS_REVOKED, ManagerEmployeeAssignment, UserClientAssignment
from app.models.employee import EmployeeClientAssignment


class SameClientValidationError(Exception):
    pass


def add_team_member(
    db: Session, *, user_client_assignment_id: uuid.UUID, employee_id: uuid.UUID
) -> tuple[ManagerEmployeeAssignment, bool]:
    """
    Adds an explicit team member for a TEAM_SCOPED Client Manager
    relationship, enforcing that the employee's current client matches the
    manager's own client relationship (FLOW.md §12 Gate 5: "same-client
    validation") — a manager can never be given visibility into another
    client's employee this way.
    """
    manager_assignment = (
        db.query(UserClientAssignment).filter(UserClientAssignment.id == user_client_assignment_id).first()
    )
    if not manager_assignment:
        raise ValueError("user_client_assignment not found")

    employee_client = (
        db.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.employee_id == employee_id, EmployeeClientAssignment.status == "CURRENT")
        .first()
    )
    if not employee_client or employee_client.client_id != manager_assignment.client_id:
        raise SameClientValidationError(
            "Employee is not currently assigned to the same client as this manager relationship"
        )

    existing = (
        db.query(ManagerEmployeeAssignment)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == user_client_assignment_id,
            ManagerEmployeeAssignment.employee_id == employee_id,
            ManagerEmployeeAssignment.status == STATUS_ACTIVE,
        )
        .first()
    )
    if existing:
        return existing, False

    row = ManagerEmployeeAssignment(user_client_assignment_id=user_client_assignment_id, employee_id=employee_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, True


def revoke_team_member(db: Session, *, assignment_id: uuid.UUID) -> ManagerEmployeeAssignment | None:
    row = db.query(ManagerEmployeeAssignment).filter(ManagerEmployeeAssignment.id == assignment_id).first()
    if not row:
        return None
    if row.status == STATUS_ACTIVE:
        row.status = STATUS_REVOKED
        row.revoked_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
    return row
