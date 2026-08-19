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
    client_manager_name: str = "",
    client_manager_email: str = "",
    client_manager_phone: str = "",
    work_pattern: str = "",
    public_holiday_calendar: str = "",
) -> tuple[EmployeeClientAssignment, bool]:
    """
    Idempotent upsert by source_key (FLOW.md §6: 'idempotent source key').
    Per-assignment Client Manager/work-pattern/public-holiday fields are
    refreshed on every sync run (legacy's proven "refresh manager/contact/
    title fields" behavior for a row that stays current) - an existing
    row's values are overwritten with the latest source values, never
    left stale, since these are genuinely the live BambooHR-sourced
    values for this specific client engagement.
    """
    existing = db.query(EmployeeClientAssignment).filter(EmployeeClientAssignment.source_key == source_key).first()
    if existing:
        existing.status = "CURRENT"
        existing.end_date = None
        existing.client_manager_name = client_manager_name
        existing.client_manager_email = client_manager_email
        existing.client_manager_phone = client_manager_phone
        existing.work_pattern = work_pattern
        existing.public_holiday_calendar = public_holiday_calendar
        db.flush()
        return existing, False

    assignment = EmployeeClientAssignment(
        employee_id=employee_id,
        client_id=client_id,
        source_key=source_key,
        status="CURRENT",
        start_date=start_date,
        client_manager_name=client_manager_name,
        client_manager_email=client_manager_email,
        client_manager_phone=client_manager_phone,
        work_pattern=work_pattern,
        public_holiday_calendar=public_holiday_calendar,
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
