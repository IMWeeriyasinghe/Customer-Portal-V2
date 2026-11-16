import uuid
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import remove_empty_values
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType


def upsert_leave_type(
    db: Session, *, bamboo_type_id: str, name: str, units: str = "hours"
) -> tuple[LeaveType, bool]:
    existing = db.query(LeaveType).filter(LeaveType.bamboo_type_id == bamboo_type_id).first()
    payload = remove_empty_values({"name": name, "units": units})
    if existing:
        for key, value in payload.items():
            setattr(existing, key, value)
        db.flush()
        return existing, False

    leave_type = LeaveType(bamboo_type_id=bamboo_type_id, **payload)
    db.add(leave_type)
    db.flush()
    return leave_type, True


def upsert_leave_balance_snapshot(
    db: Session,
    *,
    employee_id: uuid.UUID,
    client_id: uuid.UUID | None,
    leave_type_id: uuid.UUID,
    as_of_date: date,
    balance: float,
    used_year_to_date: float,
    units: str,
    retrieved_at: datetime,
    time_accrued: float | None = None,
    available_balance: float | None = None,
    time_scheduled: float | None = None,
    adjustments: float | None = None,
    balance_effective_date: date | None = None,
) -> tuple[LeaveBalanceSnapshot, bool]:
    """Idempotent by (employee, leave_type, as_of_date) — a re-run for the same day updates in place."""
    existing = (
        db.query(LeaveBalanceSnapshot)
        .filter(
            LeaveBalanceSnapshot.employee_id == employee_id,
            LeaveBalanceSnapshot.leave_type_id == leave_type_id,
            LeaveBalanceSnapshot.as_of_date == as_of_date,
        )
        .first()
    )
    if existing:
        existing.client_id = client_id
        existing.balance = balance
        existing.used_year_to_date = used_year_to_date
        existing.units = units
        existing.retrieved_at = retrieved_at
        # Accrual metrics mirror the latest BambooHR read exactly (None
        # included) - a value BambooHR no longer supplies must not linger
        # and be presented as current.
        existing.time_accrued = time_accrued
        existing.available_balance = available_balance
        existing.time_scheduled = time_scheduled
        existing.adjustments = adjustments
        existing.balance_effective_date = balance_effective_date
        db.flush()
        return existing, False

    snapshot = LeaveBalanceSnapshot(
        employee_id=employee_id,
        client_id=client_id,
        leave_type_id=leave_type_id,
        as_of_date=as_of_date,
        balance=balance,
        used_year_to_date=used_year_to_date,
        units=units,
        retrieved_at=retrieved_at,
        time_accrued=time_accrued,
        available_balance=available_balance,
        time_scheduled=time_scheduled,
        adjustments=adjustments,
        balance_effective_date=balance_effective_date,
    )
    db.add(snapshot)
    db.flush()
    return snapshot, True


def upsert_leave_request(
    db: Session,
    *,
    bamboo_request_id: str,
    employee_id: uuid.UUID,
    client_id: uuid.UUID | None,
    leave_type_id: uuid.UUID,
    status: str,
    start_date: date,
    end_date: date,
    amount: float,
    units: str,
) -> tuple[LeaveRequest, bool]:
    """Idempotent by bamboo_request_id (FLOW.md §6: 'Unique Bamboo request')."""
    existing = db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id == bamboo_request_id).first()
    if existing:
        existing.client_id = client_id
        existing.status = status
        existing.start_date = start_date
        existing.end_date = end_date
        existing.amount = amount
        existing.units = units
        db.flush()
        return existing, False

    request = LeaveRequest(
        bamboo_request_id=bamboo_request_id,
        employee_id=employee_id,
        client_id=client_id,
        leave_type_id=leave_type_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        amount=amount,
        units=units,
    )
    db.add(request)
    db.flush()
    return request, True
