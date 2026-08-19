import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_scope
from app.core.db import get_db
from app.repositories.employees import (
    current_client_for_employee,
    get_visible_employee,
    list_visible_employees,
    visible_client_relationships_for_employee,
)
from app.repositories.leave_reads import list_leave_balances_for_employee, list_leave_requests_for_employee
from app.schemas.leave import LeaveBalanceOut, LeaveRequestOut
from app.schemas.staff import ClientRelationshipOut, StaffDetail, StaffListItem
from app.services.scope import Scope

router = APIRouter(prefix="/staff", tags=["staff"])


def _to_list_item(db: Session, scope: Scope, employee) -> StaffListItem:
    client_id, client_name, is_bench = current_client_for_employee(db, scope, employee.id)
    return StaffListItem(
        employee_id=employee.id,
        display_name=employee.display_name or f"{employee.first_name} {employee.last_name}".strip(),
        job_title=employee.job_title,
        status=employee.status,
        client_id=client_id,
        client_name=client_name,
        is_internal_bench=is_bench,
    )


@router.get("", response_model=list[StaffListItem])
def list_staff(
    response: Response,
    client_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, description="Search over name, job title, and work email"),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> list[StaffListItem]:
    """
    Server-enforced scope (never widened by client_id/q/limit/offset —
    FLOW.md §4 rule 7). Pagination is optional and additive: omitting
    limit/offset returns every visible row, as before, for backward
    compatibility; total match count is always reported via
    X-Total-Count so a caller can page without a second round trip.
    """
    employees, total = list_visible_employees(
        db, scope, client_id_filter=client_id, search=q, limit=limit, offset=offset
    )
    response.headers["X-Total-Count"] = str(total)
    return [_to_list_item(db, scope, e) for e in employees]


@router.get("/{employee_id}", response_model=StaffDetail)
def get_staff_detail(
    employee_id: uuid.UUID,
    client_id: uuid.UUID | None = Query(
        default=None,
        description="Show this specific client relationship; must be one the caller is authorized to see",
    ),
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> StaffDetail:
    employee = get_visible_employee(db, scope, employee_id)
    if not employee:
        # Identical response for "does not exist" and "not in scope"
        # (FLOW.md §13 case 12) — never reveal which one it was.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    # Scope-intersected: a Client A-only caller never sees Anna's Client B
    # relationship, even though Anna herself is visible to them (via
    # Client A). Duplicate CURRENT rows for the same client collapse to
    # one authoritative relationship (visible_client_relationships_for_employee).
    relationships = [
        ClientRelationshipOut(client_id=cid, client_name=name, is_internal_bench=is_bench)
        for cid, name, is_bench in visible_client_relationships_for_employee(db, scope, employee.id)
    ]

    if client_id is not None:
        match = next((r for r in relationships if r.client_id == client_id), None)
        if not match:
            # Same "not found" treatment as an out-of-scope employee_id —
            # never reveal whether the relationship exists but is hidden.
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
        primary = match
    elif relationships:
        primary = relationships[0]
    else:
        primary = None

    return StaffDetail(
        employee_id=employee.id,
        display_name=employee.display_name or f"{employee.first_name} {employee.last_name}".strip(),
        job_title=employee.job_title,
        status=employee.status,
        client_id=primary.client_id if primary else None,
        client_name=primary.client_name if primary else None,
        is_internal_bench=primary.is_internal_bench if primary else False,
        client_relationships=relationships,
        first_name=employee.first_name,
        last_name=employee.last_name,
        work_email=employee.work_email,
        photo_url=employee.photo_url,
        work_pattern=employee.work_pattern,
        public_holiday_calendar=employee.public_holiday_calendar,
    )


def _require_visible_employee(db: Session, scope: Scope, employee_id: uuid.UUID):
    employee = get_visible_employee(db, scope, employee_id)
    if not employee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return employee


@router.get("/{employee_id}/leave-balances", response_model=list[LeaveBalanceOut])
def get_staff_leave_balances(
    employee_id: uuid.UUID,
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> list[LeaveBalanceOut]:
    employee = _require_visible_employee(db, scope, employee_id)
    rows = list_leave_balances_for_employee(db, employee.id)
    return [
        LeaveBalanceOut(
            leave_type_name=type_name,
            as_of_date=snapshot.as_of_date,
            balance=float(snapshot.balance),
            used_year_to_date=float(snapshot.used_year_to_date),
            units=snapshot.units,
        )
        for snapshot, type_name in rows
    ]


@router.get("/{employee_id}/leave-requests", response_model=list[LeaveRequestOut])
def get_staff_leave_requests(
    employee_id: uuid.UUID,
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> list[LeaveRequestOut]:
    employee = _require_visible_employee(db, scope, employee_id)
    rows = list_leave_requests_for_employee(db, employee.id)
    return [
        LeaveRequestOut(
            leave_type_name=type_name,
            bamboo_request_id=req.bamboo_request_id,
            status=req.status,
            start_date=req.start_date,
            end_date=req.end_date,
            amount=float(req.amount),
            units=req.units,
        )
        for req, type_name in rows
    ]
