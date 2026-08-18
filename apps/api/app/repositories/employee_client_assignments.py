import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.models.employee import EmployeeClientAssignment


def upsert_employee_client_assignment(
    db: Session,
    *,
    employee_id: uuid.UUID,
    client_id: uuid.UUID,
    source_key: str,
    start_date: date | None = None,
) -> tuple[EmployeeClientAssignment, bool]:
    """Idempotent upsert by source_key (FLOW.md §6: 'idempotent source key')."""
    existing = db.query(EmployeeClientAssignment).filter(EmployeeClientAssignment.source_key == source_key).first()
    if existing:
        existing.status = "CURRENT"
        existing.end_date = None
        db.flush()
        return existing, False

    assignment = EmployeeClientAssignment(
        employee_id=employee_id,
        client_id=client_id,
        source_key=source_key,
        status="CURRENT",
        start_date=start_date,
    )
    db.add(assignment)
    db.flush()
    return assignment, True


def close_stale_assignments_for_employee(
    db: Session, *, employee_id: uuid.UUID, keep_source_keys: set[str], as_of: date
) -> int:
    """
    Closes (never deletes — FLOW.md §10) CURRENT assignments for this
    employee whose source_key is not in keep_source_keys. Callers must
    only invoke this for an employee whose Client Details fetch for this
    run actually succeeded — a failed/ambiguous fetch must pass an empty
    keep set AND skip calling this function entirely, never call it with
    an empty keep set that would wrongly close every real assignment.
    """
    stale = (
        db.query(EmployeeClientAssignment)
        .filter(
            EmployeeClientAssignment.employee_id == employee_id,
            EmployeeClientAssignment.status == "CURRENT",
            ~EmployeeClientAssignment.source_key.in_(keep_source_keys) if keep_source_keys else True,
        )
        .all()
    )
    for row in stale:
        row.status = "CLOSED"
        row.end_date = as_of
    db.flush()
    return len(stale)
