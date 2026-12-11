import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_permissions, get_scope
from app.core.db import get_db
from app.models.employee import Employee
from app.models.leave import LeaveRequest
from app.models.leave_approval import SYNTHETIC_PREFIX
from app.models.rbac import PERM_LEAVE_APPROVE_ALL, ROLE_PORTAL_SUPER_ADMINISTRATOR
from app.repositories.employees import visible_client_relationships_for_employees
from app.repositories.leave_reads import list_current_team_balances, list_scoped_leave_requests
from app.schemas.leave import ClientRef, RecentRequestRow, TeamBalanceRow, TeamLeaveTypeBalance
from app.schemas.leave_approvals import ApprovalHistoryEvent
from app.services.display_name import resolve_display_name
from app.services.leave_approval_provenance import (
    Viewer,
    history_for_request,
    is_synthetic,
    provenance_for_requests,
)
from app.services.permissions import PermissionSet
from app.services.scope import Scope

router = APIRouter(prefix="/leave", tags=["leave"])


def _compat_client_fields(
    clients: list[tuple[uuid.UUID, str, bool, str, uuid.UUID]],
) -> tuple[uuid.UUID | None, str | None, bool, str]:
    """
    Derives the legacy singular client_id/client_name/is_internal_bench/
    classification fields from an employee's full current-client list -
    deliberately never "first client wins": client_name is every current
    client's name, comma-joined (so a multi-client employee's full
    relationship stays visible); client_id is a single id only when the
    employee has EXACTLY one current client (None for zero or more than
    one, rather than arbitrarily picking one of several).
    """
    if not clients:
        return None, None, False, "external"
    names = ", ".join(c[1] for c in clients)
    client_id = clients[0][0] if len(clients) == 1 else None
    is_bench = any(c[2] for c in clients)
    classification = next((c[3] for c in clients if c[3] != "external"), clients[0][3])
    return client_id, names, is_bench, classification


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
    bulk query (docs/qa/CORE_UI_PARITY.md "Leave Management Dashboard") -
    never one request per employee. Feeds both the Team Balances table
    and the type-level donut/breakdown drill-down (the frontend already
    has every type's balance for the selected employee from this same
    response, matching legacy's own client-side re-use of already-loaded
    data rather than a second fetch).
    """
    rows = list_current_team_balances(db, scope)
    # v2.30.0: synthetic DEV test employees never appear in balances.
    synthetic_ids = {
        r[0] for r in db.query(Employee.id).filter(Employee.bamboo_employee_id.startswith(SYNTHETIC_PREFIX))
    }

    grouped: dict = {}
    order: list = []
    for row in rows:
        (emp_id, employee_number, display_name, first_name, last_name,
         preferred_name, work_email, photo_url) = row[0:8]
        (type_name, balance, used_ytd, units, as_of_date, accrued, available, scheduled,
         effective_date) = row[8:]
        if emp_id in synthetic_ids:
            continue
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
                balances=[],
            )
            order.append(emp_id)
        # type_name is None for an employee with no LeaveBalanceSnapshot at
        # all (the LEFT JOIN's empty side) - never fabricate a zero-balance
        # entry for them; TeamBalanceRow.balances simply stays [], which the
        # frontend renders as "No leave balance available", never as a real
        # zero (see list_current_team_balances' docstring).
        if type_name is not None:
            grouped[emp_id].balances.append(
                TeamLeaveTypeBalance(
                    leave_type_name=type_name,
                    balance=float(balance),
                    used_year_to_date=float(used_ytd),
                    units=units,
                    as_of_date=as_of_date,
                    time_accrued=_optional_float(accrued),
                    available_balance=_optional_float(available),
                    time_scheduled=_optional_float(scheduled),
                    balance_effective_date=effective_date,
                )
            )

    # Resolve every employee's CURRENT client relationship(s) in one batched
    # call - the same authoritative, scope-correct source Assigned Team uses
    # - rather than the denormalized LeaveBalanceSnapshot.client_id column.
    client_rels = visible_client_relationships_for_employees(db, scope, set(order))
    for emp_id in order:
        rel = client_rels.get(emp_id, [])
        grouped[emp_id].clients = [ClientRef(id=c[0], name=c[1]) for c in rel]
        (
            grouped[emp_id].client_id,
            grouped[emp_id].client_name,
            grouped[emp_id].is_internal_bench,
            grouped[emp_id].classification,
        ) = _compat_client_fields(rel)

    return [grouped[emp_id] for emp_id in order]


def _optional_float(value) -> float | None:
    return None if value is None else float(value)


def _duration_days(start, end) -> int:
    """Inclusive day count, matching legacy's calculateDurationDays (docs/qa/CORE_UI_PARITY.md)."""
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
    perms: PermissionSet = Depends(get_permissions),
    db: Session = Depends(get_db),
) -> list[RecentRequestRow]:
    """
    Leave requests visible to the caller, bounded by default to the last
    `days` days - filtered/sorted/paginated client-side within that
    window, same as legacy. Pass days=0 for the full, unbounded history.
    """
    since = datetime.now(UTC).date() - timedelta(days=days) if days > 0 else None
    rows = list_scoped_leave_requests(db, scope, since=since)

    # One batched client-relationship resolution across every distinct
    # employee in this result set, instead of one call per row - the same
    # authoritative, scope-correct source Assigned Team uses.
    employee_ids = {row[0] for row in rows}
    # v2.29.0: approval origin / approver, batched, filtered for this viewer.
    provenance = provenance_for_requests(db, [row[-1] for row in rows], _viewer(scope, perms))
    client_rels = visible_client_relationships_for_employees(db, scope, employee_ids)

    result = []
    for (
        emp_id,
        employee_number,
        display_name,
        first_name,
        last_name,
        preferred_name,
        work_email,
        photo_url,
        type_name,
        req,
    ) in rows:
        rel = client_rels.get(emp_id, [])
        client_id, client_name, is_bench, classification = _compat_client_fields(rel)
        result.append(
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
                clients=[ClientRef(id=c[0], name=c[1]) for c in rel],
                client_id=client_id,
                client_name=client_name,
                is_internal_bench=is_bench,
                classification=classification,
                leave_type_name=type_name,
                bamboo_request_id=req.bamboo_request_id,
                status=req.status,
                start_date=req.start_date,
                end_date=req.end_date,
                amount=float(req.amount),
                units=req.units,
                duration_days=_duration_days(req.start_date, req.end_date),
                request_id=req.id,
                approval=provenance[req.id].as_dict() if req.id in provenance else None,
                synthetic=is_synthetic(req.bamboo_request_id),
            )
        )
    return result


def _viewer(scope: Scope, perms: PermissionSet) -> Viewer:
    """v2.30.0: internal detail (approver email/role, BambooHR last-modifier
    identity) only for the EFFECTIVE Portal Super Administrator (role, or
    leave.approve_all) - the same rule as the Leave Approvals tab - never the
    legacy users.is_portal_admin column. Everyone else sees portal approver
    names under their own visible clients only."""
    return Viewer(
        internal=ROLE_PORTAL_SUPER_ADMINISTRATOR in perms.roles or PERM_LEAVE_APPROVE_ALL in perms.permissions,
        client_ids=frozenset(scope.visible_client_ids),
    )


@router.get("/requests/{request_id}/approval-history", response_model=list[ApprovalHistoryEvent])
def get_request_approval_history(
    request_id: uuid.UUID,
    scope: Scope = Depends(get_scope),
    perms: PermissionSet = Depends(get_permissions),
    db: Session = Depends(get_db),
) -> list[ApprovalHistoryEvent]:
    """Chronological approval history of one request the caller can already
    see in Recent Requests (same scope rules; otherwise 404 - existence never
    leaks). Information that was never recorded is marked unavailable."""
    from app.repositories.leave_reads import _scoped_employee_ids

    request = db.get(LeaveRequest, request_id)
    allowed = _scoped_employee_ids(scope, db)
    if request is None or (allowed is not None and request.employee_id not in allowed):
        raise HTTPException(status_code=404, detail="Not found")
    return [ApprovalHistoryEvent(**e) for e in history_for_request(db, request, _viewer(scope, perms))]
