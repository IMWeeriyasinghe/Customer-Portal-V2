from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_scope
from app.core.db import get_db
from app.repositories.leave_reads import list_current_team_balances, list_scoped_leave_requests
from app.schemas.leave import RecentRequestRow, TeamBalanceRow, TeamLeaveTypeBalance
from app.services.scope import Scope

router = APIRouter(prefix="/leave", tags=["leave"])


def _display_name(display_name: str, first_name: str, last_name: str) -> str:
    """Same fallback as staff.py's _to_list_item - display_name can be blank in real Bamboo data."""
    return display_name or f"{first_name} {last_name}".strip()


@router.get("/team-balances", response_model=list[TeamBalanceRow])
def get_team_balances(scope: Scope = Depends(get_scope), db: Session = Depends(get_db)) -> list[TeamBalanceRow]:
    """
    Current leave balances for every employee visible to the caller, one
    bulk query (docs/CORE_UI_PARITY.md "Leave Management Dashboard") -
    never one request per employee. Feeds both the Team Balances table
    and the type-level donut/breakdown drill-down (the frontend already
    has every type's balance for the selected employee from this same
    response, matching legacy's own client-side re-use of already-loaded
    data rather than a second fetch).
    """
    rows = list_current_team_balances(db, scope)

    grouped: dict = {}
    order: list = []
    for row in rows:
        emp_id, employee_number, display_name, first_name, last_name, photo_url = row[0:6]
        client_id, client_name, is_bench, classification, type_name, balance, used_ytd, units = row[6:]
        if emp_id not in grouped:
            grouped[emp_id] = TeamBalanceRow(
                employee_id=emp_id,
                employee_number=employee_number,
                employee_name=_display_name(display_name, first_name, last_name),
                has_photo=bool(photo_url),
                client_id=client_id,
                client_name=client_name,
                is_internal_bench=bool(is_bench),
                classification=classification or "external",
                balances=[],
            )
            order.append(emp_id)
        grouped[emp_id].balances.append(
            TeamLeaveTypeBalance(
                leave_type_name=type_name,
                balance=float(balance),
                used_year_to_date=float(used_ytd),
                units=units,
            )
        )

    return [grouped[emp_id] for emp_id in order]


def _duration_days(start, end) -> int:
    """Inclusive day count, matching legacy's calculateDurationDays (docs/CORE_UI_PARITY.md)."""
    return max(1, (end - start).days + 1)


@router.get("/recent-requests", response_model=list[RecentRequestRow])
def get_recent_requests(
    scope: Scope = Depends(get_scope), db: Session = Depends(get_db)
) -> list[RecentRequestRow]:
    """Every leave request visible to the caller - filtered/sorted/paginated client-side, same as legacy."""
    rows = list_scoped_leave_requests(db, scope)
    return [
        RecentRequestRow(
            employee_id=emp_id,
            employee_number=employee_number,
            employee_name=_display_name(display_name, first_name, last_name),
            has_photo=bool(photo_url),
            client_id=client_id,
            client_name=client_name,
            is_internal_bench=bool(is_bench),
            classification=classification or "external",
            leave_type_name=type_name,
            bamboo_request_id=req.bamboo_request_id,
            status=req.status,
            start_date=req.start_date,
            end_date=req.end_date,
            amount=float(req.amount),
            units=req.units,
            duration_days=_duration_days(req.start_date, req.end_date),
        )
        for (
            emp_id,
            employee_number,
            display_name,
            first_name,
            last_name,
            photo_url,
            client_id,
            client_name,
            is_bench,
            classification,
            type_name,
            req,
        ) in rows
    ]
