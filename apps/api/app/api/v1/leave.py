from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_scope
from app.core.db import get_db
from app.repositories.leave_reads import list_current_team_balances, list_scoped_leave_requests
from app.schemas.leave import RecentRequestRow, TeamBalanceRow, TeamLeaveTypeBalance
from app.services.display_name import resolve_display_name
from app.services.scope import Scope

router = APIRouter(prefix="/leave", tags=["leave"])

# Default recent-requests window: enough for typical use (recent activity,
# not the full ever-growing history) while keeping the payload/latency
# bounded - confirmed live: an unbounded fetch of this endpoint hit 880KB
# and 7.8s on Dev's current data volume. days=0 opts out entirely and
# returns full history, for the rare case someone genuinely needs it.
DEFAULT_RECENT_REQUESTS_WINDOW_DAYS = 90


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
        (emp_id, employee_number, display_name, first_name, last_name,
         preferred_name, work_email, photo_url) = row[0:8]
        client_id, client_name, is_bench, classification, type_name, balance, used_ytd, units = row[8:]
        if emp_id not in grouped:
            grouped[emp_id] = TeamBalanceRow(
                employee_id=emp_id,
                employee_number=employee_number,
                employee_name=resolve_display_name(
                    preferred_name, display_name, first_name, last_name, work_email
                ),
                first_name=first_name,
                last_name=last_name,
                preferred_name=preferred_name,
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
    days: int = Query(
        default=DEFAULT_RECENT_REQUESTS_WINDOW_DAYS,
        ge=0,
        description=(
            f"Only include requests starting in the last N days (default "
            f"{DEFAULT_RECENT_REQUESTS_WINDOW_DAYS}). 0 returns full history."
        ),
    ),
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> list[RecentRequestRow]:
    """
    Leave requests visible to the caller, bounded by default to the last
    `days` days - filtered/sorted/paginated client-side within that
    window, same as legacy. Pass days=0 for the full, unbounded history.
    """
    since = datetime.now(UTC).date() - timedelta(days=days) if days > 0 else None
    rows = list_scoped_leave_requests(db, scope, since=since)
    return [
        RecentRequestRow(
            employee_id=emp_id,
            employee_number=employee_number,
            employee_name=resolve_display_name(
                preferred_name, display_name, first_name, last_name, work_email
            ),
            first_name=first_name,
            last_name=last_name,
            preferred_name=preferred_name,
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
            preferred_name,
            work_email,
            photo_url,
            client_id,
            client_name,
            is_bench,
            classification,
            type_name,
            req,
        ) in rows
    ]
