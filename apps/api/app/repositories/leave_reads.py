import uuid

from sqlalchemy.orm import Session

from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType


def list_leave_balances_for_employee(
    db: Session, employee_id: uuid.UUID
) -> list[tuple[LeaveBalanceSnapshot, str]]:
    rows = (
        db.query(LeaveBalanceSnapshot, LeaveType.name)
        .join(LeaveType, LeaveType.id == LeaveBalanceSnapshot.leave_type_id)
        .filter(LeaveBalanceSnapshot.employee_id == employee_id)
        .order_by(LeaveBalanceSnapshot.as_of_date.desc())
        .all()
    )
    return rows


def list_leave_requests_for_employee(db: Session, employee_id: uuid.UUID) -> list[tuple[LeaveRequest, str]]:
    rows = (
        db.query(LeaveRequest, LeaveType.name)
        .join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .filter(LeaveRequest.employee_id == employee_id)
        .order_by(LeaveRequest.start_date.desc())
        .all()
    )
    return rows
