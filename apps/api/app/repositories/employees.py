import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import remove_empty_values
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.services.scope import Scope


def upsert_employee(db: Session, *, bamboo_employee_id: str, **fields: Any) -> tuple[Employee, bool]:
    """
    Idempotent upsert by bamboo_employee_id. Blank incoming fields never
    overwrite an existing value (FLOW.md §10) — a field present in a
    supporting source (directory/custom report) but blank for a given
    employee simply leaves the previously synced value untouched.
    """
    existing = db.query(Employee).filter(Employee.bamboo_employee_id == bamboo_employee_id).first()
    payload = remove_empty_values(fields)

    if existing:
        for key, value in payload.items():
            setattr(existing, key, value)
        db.flush()
        return existing, False

    employee = Employee(bamboo_employee_id=bamboo_employee_id, **payload)
    db.add(employee)
    db.flush()
    return employee, True


def current_client_for_employee(db: Session, employee_id: uuid.UUID) -> tuple[uuid.UUID, str] | tuple[None, None]:
    row = (
        db.query(EmployeeClientAssignment.client_id, Client.name)
        .join(Client, Client.id == EmployeeClientAssignment.client_id)
        .filter(EmployeeClientAssignment.employee_id == employee_id, EmployeeClientAssignment.status == "CURRENT")
        .first()
    )
    if not row:
        return None, None
    return row[0], row[1]


def list_visible_employees(
    db: Session, scope: Scope, *, client_id_filter: uuid.UUID | None = None
) -> list[Employee]:
    """
    Enforces scope server-side regardless of any caller-supplied filter
    (FLOW.md §4 rule 7, §13 case 3): a client_id_filter can only ever
    narrow the caller's own visible scope, never expand it. An
    out-of-scope filter yields an empty list, not an error, so scope
    cannot be probed by trial and error.
    """
    if scope.is_portal_admin:
        query = db.query(Employee)
        if client_id_filter is not None:
            visible_ids = _current_employee_ids_for_client_admin(db, client_id_filter)
            query = query.filter(Employee.id.in_(visible_ids)) if visible_ids else query.filter(False)
        return query.order_by(Employee.display_name).all()

    visible_ids = set(scope.visible_employee_ids)
    if client_id_filter is not None:
        if client_id_filter not in scope.visible_client_ids:
            return []
        in_client = _current_employee_ids_for_client_admin(db, client_id_filter)
        visible_ids &= in_client

    if not visible_ids:
        return []

    return db.query(Employee).filter(Employee.id.in_(visible_ids)).order_by(Employee.display_name).all()


def _current_employee_ids_for_client_admin(db: Session, client_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        db.query(EmployeeClientAssignment.employee_id)
        .filter(EmployeeClientAssignment.client_id == client_id, EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    return {row[0] for row in rows}


def get_visible_employee(db: Session, scope: Scope, employee_id: uuid.UUID) -> Employee | None:
    """Returns None for both a nonexistent id and an out-of-scope id (FLOW.md §13 case 12: identical treatment)."""
    if not scope.can_see_employee(employee_id):
        return None
    return db.query(Employee).filter(Employee.id == employee_id).first()
