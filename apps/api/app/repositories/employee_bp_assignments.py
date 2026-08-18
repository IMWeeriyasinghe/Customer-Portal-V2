import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.assignment import STATUS_ACTIVE, STATUS_REVOKED, EmployeeBPAssignment


def grant_bp_assignment(
    db: Session, *, user_id: uuid.UUID, employee_id: uuid.UUID
) -> tuple[EmployeeBPAssignment, bool]:
    """
    Launch default: one active BP per employee (FLOW.md §17) — granting a
    new BP does not automatically revoke a different existing one; the
    caller (admin UI) is expected to revoke the old relationship first if
    the business rule requires exclusivity, keeping that decision explicit
    and auditable rather than an implicit side effect here.
    """
    existing = (
        db.query(EmployeeBPAssignment)
        .filter(
            EmployeeBPAssignment.user_id == user_id,
            EmployeeBPAssignment.employee_id == employee_id,
            EmployeeBPAssignment.status == STATUS_ACTIVE,
        )
        .first()
    )
    if existing:
        return existing, False

    row = EmployeeBPAssignment(user_id=user_id, employee_id=employee_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, True


def revoke_bp_assignment(db: Session, *, assignment_id: uuid.UUID) -> EmployeeBPAssignment | None:
    row = db.query(EmployeeBPAssignment).filter(EmployeeBPAssignment.id == assignment_id).first()
    if not row:
        return None
    if row.status == STATUS_ACTIVE:
        row.status = STATUS_REVOKED
        row.revoked_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
    return row
