import uuid
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.integrations.bamboo.time_off import as_utc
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
    bamboo_created_at: datetime | None = None,
    bamboo_updated_at: datetime | None = None,
    bamboo_last_changed_by: str | None = None,
    approve_action: bool | None = None,
    bypass_action: bool | None = None,
    request_version: str | None = None,
) -> tuple[LeaveRequest, bool]:
    """Idempotent by bamboo_request_id (FLOW.md §6: 'Unique Bamboo request').

    v2.28.0 stale-write guard: when both the stored and the incoming row carry
    a BambooHR `updated` timestamp, an incoming row OLDER than the stored one
    never overwrites it (e.g. a sync fetch that started before a portal
    decision was confirmed). The Team Member Leave Approval metadata
    columns are only written when supplied."""
    existing = db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id == bamboo_request_id).first()
    if existing:
        stored = as_utc(existing.bamboo_updated_at)
        incoming = as_utc(bamboo_updated_at)
        if stored is not None and incoming is not None and incoming < stored:
            return existing, False
        existing.client_id = client_id
        existing.status = status
        existing.start_date = start_date
        existing.end_date = end_date
        existing.amount = amount
        existing.units = units
        _apply_approval_metadata(
            existing,
            bamboo_created_at=bamboo_created_at,
            bamboo_updated_at=bamboo_updated_at,
            bamboo_last_changed_by=bamboo_last_changed_by,
            approve_action=approve_action,
            bypass_action=bypass_action,
            request_version=request_version,
        )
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
    _apply_approval_metadata(
        request,
        bamboo_created_at=bamboo_created_at,
        bamboo_updated_at=bamboo_updated_at,
        bamboo_last_changed_by=bamboo_last_changed_by,
        approve_action=approve_action,
        bypass_action=bypass_action,
        request_version=request_version,
    )
    db.add(request)
    db.flush()
    return request, True


def _apply_approval_metadata(request: LeaveRequest, **values) -> None:
    for key, value in values.items():
        if value is not None:
            setattr(request, key, value)
