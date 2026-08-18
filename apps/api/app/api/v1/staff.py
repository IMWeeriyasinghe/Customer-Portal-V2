import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_scope
from app.core.db import get_db
from app.repositories.employees import (
    current_client_for_employee,
    get_visible_employee,
    list_visible_employees,
)
from app.schemas.staff import StaffDetail, StaffListItem
from app.services.scope import Scope

router = APIRouter(prefix="/staff", tags=["staff"])


def _to_list_item(db: Session, employee) -> StaffListItem:
    client_id, client_name = current_client_for_employee(db, employee.id)
    return StaffListItem(
        employee_id=employee.id,
        display_name=employee.display_name or f"{employee.first_name} {employee.last_name}".strip(),
        job_title=employee.job_title,
        status=employee.status,
        client_id=client_id,
        client_name=client_name,
    )


@router.get("", response_model=list[StaffListItem])
def list_staff(
    client_id: uuid.UUID | None = None,
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> list[StaffListItem]:
    employees = list_visible_employees(db, scope, client_id_filter=client_id)
    return [_to_list_item(db, e) for e in employees]


@router.get("/{employee_id}", response_model=StaffDetail)
def get_staff_detail(
    employee_id: uuid.UUID,
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> StaffDetail:
    employee = get_visible_employee(db, scope, employee_id)
    if not employee:
        # Identical response for "does not exist" and "not in scope"
        # (FLOW.md §13 case 12) — never reveal which one it was.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    client_id, client_name = current_client_for_employee(db, employee.id)
    return StaffDetail(
        employee_id=employee.id,
        display_name=employee.display_name or f"{employee.first_name} {employee.last_name}".strip(),
        job_title=employee.job_title,
        status=employee.status,
        client_id=client_id,
        client_name=client_name,
        first_name=employee.first_name,
        last_name=employee.last_name,
        work_email=employee.work_email,
        photo_url=employee.photo_url,
        work_pattern=employee.work_pattern,
        public_holiday_calendar=employee.public_holiday_calendar,
    )
