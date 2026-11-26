import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_scope
from app.core.db import get_db
from app.repositories.employees import (
    client_managers_for_employee_client,
    get_visible_employee,
    list_visible_employees,
    visible_client_relationships_for_employee,
    visible_client_relationships_for_employees,
)
from app.repositories.leave_reads import list_leave_balances_for_employee, list_leave_requests_for_employee
from app.schemas.leave import LeaveBalanceOut, LeaveRequestOut
from app.schemas.staff import ClientManagerOut, ClientRelationshipOut, StaffDetail, StaffListItem
from app.services.display_name import resolve_display_name
from app.services.image_sniff import ALLOWED_IMAGE_CONTENT_TYPES, sniff_image_content_type
from app.services.scope import Scope

router = APIRouter(prefix="/staff", tags=["staff"])


def _to_list_items_for_employee(
    employee, relationships: list[tuple[uuid.UUID, str, bool, str, uuid.UUID]], *, hr_detail_visible: bool
) -> list[StaffListItem]:
    """
    One StaffListItem per visible CURRENT employee-client assignment
    (Task 5) - an employee assigned to two clients the caller can see
    produces two rows here, each carrying its own assignment_id/client_id
    so the frontend never has to guess which row is which. An employee
    with no visible CURRENT assignment at all (a future starter, or a
    caller whose scope hides every one of their real relationships)
    still produces exactly one row, with client fields left blank -
    never silently dropped from the list.

    Takes the employee's already-fetched relationship rows directly
    (batched once for the whole roster by the caller - see
    visible_client_relationships_for_employees - rather than querying per
    employee here, which used to be an N+1: one query per visible
    employee for a single /staff list response).
    """
    display_name = resolve_display_name(
        employee.preferred_name,
        employee.display_name,
        employee.first_name,
        employee.last_name,
        employee.work_email,
    )
    base_fields = dict(
        employee_id=employee.id,
        employee_number=employee.employee_number,
        display_name=display_name,
        first_name=employee.first_name,
        last_name=employee.last_name,
        preferred_name=employee.preferred_name,
        job_title=employee.job_title,
        status=employee.status,
        mobile_phone=employee.mobile_phone,
        # Redacted only for a viewer without manager-equivalent HR detail.
        # As of the 2026-09 correction org_wide_viewer keeps hr_detail_visible
        # (sees DOB for in-scope employees, like a Client Manager); DOB still
        # only ever rides scope-filtered rows, so an out-of-scope employee's
        # DOB is never reachable regardless of this flag.
        date_of_birth=employee.date_of_birth if hr_detail_visible else None,
        has_photo=bool(employee.photo_url),
        employment_lifecycle_state=employee.employment_lifecycle_state,
        hire_date=employee.hire_date,
    )
    if not relationships:
        return [StaffListItem(**base_fields)]

    return [
        StaffListItem(
            **base_fields,
            client_id=client_id,
            client_name=client_name,
            is_internal_bench=is_bench,
            classification=classification,
            assignment_id=assignment_id,
        )
        for client_id, client_name, is_bench, classification, assignment_id in relationships
    ]


@router.get("", response_model=list[StaffListItem])
def list_staff(
    response: Response,
    client_id: uuid.UUID | None = None,
    q: str | None = Query(
        default=None, description="Search over name, job title, work email, and Employee Number"
    ),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> list[StaffListItem]:
    """
    Server-enforced scope (never widened by client_id/q/limit/offset —
    FLOW.md §4 rule 7). One row per visible employee-client assignment
    (Task 5) - client_id, when given, narrows to rows for that specific
    client only (an employee visible via a different client relationship
    but with no row at THIS client is excluded entirely, not shown with
    blank client fields). X-Total-Count reports the total number of
    VISIBLE ASSIGNMENT ROWS after every filter (never a count of unique
    employees - a multi-client employee legitimately contributes more
    than one to this count, so callers must not label it "employees").
    Pagination (limit/offset) is optional and additive, applied to this
    same row-level count; omitting them returns every visible row, as
    before, for backward compatibility.
    """
    employees, _ = list_visible_employees(db, scope, search=q)
    relationships_by_employee = visible_client_relationships_for_employees(
        db, scope, {employee.id for employee in employees}
    )
    rows: list[StaffListItem] = []
    for employee in employees:
        for item in _to_list_items_for_employee(
            employee, relationships_by_employee.get(employee.id, []), hr_detail_visible=scope.hr_detail_visible
        ):
            if client_id is not None:
                if item.client_id != client_id:
                    continue
            rows.append(item)

    total = len(rows)
    response.headers["X-Total-Count"] = str(total)
    if limit is not None:
        rows = rows[offset : offset + limit]
    elif offset:
        rows = rows[offset:]
    return rows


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
    # Client A). At most one row per client (visible_client_relationships_for_employee).
    all_relationships = [
        ClientRelationshipOut(
            client_id=cid, client_name=name, is_internal_bench=is_bench,
            classification=classification, assignment_id=assignment_id,
        )
        for cid, name, is_bench, classification, assignment_id in visible_client_relationships_for_employee(
            db, scope, employee.id
        )
    ]

    if client_id is not None:
        match = next((r for r in all_relationships if r.client_id == client_id), None)
        if not match:
            # Same "not found" treatment as an out-of-scope employee_id —
            # never reveal whether the relationship exists but is hidden.
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
        primary = match
        # Task 6 - a request scoped to one specific row (client_id given,
        # as the redesigned Assigned Team table always does) returns ONLY
        # that one relationship, never the employee's other relationships
        # - the frontend must never receive relationships it didn't ask
        # for and would have to filter out itself. A caller that omits
        # client_id (e.g. an external API consumer, or the Admin picker)
        # keeps the full list for backward compatibility.
        relationships = [match]
    elif all_relationships:
        primary = all_relationships[0]
        relationships = all_relationships
    else:
        primary = None
        relationships = all_relationships

    return StaffDetail(
        employee_id=employee.id,
        employee_number=employee.employee_number,
        display_name=resolve_display_name(
            employee.preferred_name,
            employee.display_name,
            employee.first_name,
            employee.last_name,
            employee.work_email,
        ),
        preferred_name=employee.preferred_name,
        job_title=employee.job_title,
        status=employee.status,
        client_id=primary.client_id if primary else None,
        client_name=primary.client_name if primary else None,
        is_internal_bench=primary.is_internal_bench if primary else False,
        classification=primary.classification if primary else "external",
        mobile_phone=employee.mobile_phone,
        date_of_birth=employee.date_of_birth if scope.hr_detail_visible else None,
        has_photo=bool(employee.photo_url),
        employment_lifecycle_state=employee.employment_lifecycle_state,
        client_relationships=relationships,
        first_name=employee.first_name,
        last_name=employee.last_name,
        work_email=employee.work_email,
        hire_date=employee.hire_date,
        work_pattern=employee.work_pattern,
        public_holiday_calendar=employee.public_holiday_calendar,
        manager_name=employee.manager_name,
        manager_email=employee.manager_email,
        manager_employee_number=employee.manager_employee_number,
        bamboo_employee_id=employee.bamboo_employee_id,
        manager_bamboo_id=employee.manager_bamboo_id,
        # Client Assignment section (Task 4/5) - ONLY the Client Manager(s)
        # actually linked to THIS employee's CURRENT assignment(s) at the
        # selected client (via employee_client_assignment_managers), never
        # every manager registered for the client. primary is already the
        # one scope-validated relationship this response is about (either
        # the explicitly-requested client_id, or the first of the full list
        # for a backward-compatible caller that omitted client_id), and
        # employee has passed get_visible_employee - so both args are
        # already scope-safe.
        client_managers=(
            [
                ClientManagerOut(id=m.id, name=m.manager_name, email=m.manager_email, phone=m.manager_phone)
                for m in client_managers_for_employee_client(db, employee.id, primary.client_id)
            ]
            if primary
            else []
        ),
    )


def _require_visible_employee(db: Session, scope: Scope, employee_id: uuid.UUID):
    employee = get_visible_employee(db, scope, employee_id)
    if not employee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return employee


# BambooHR photoUrl values seen in practice are simple https:// image
# links (never something requiring our API key - see
# docs/qa/CORE_UI_PARITY.md "Assigned Team" photo investigation). This proxy
# exists so the browser never fetches a third-party URL directly (no
# referrer/URL leakage of who's looking at whom) and so photo visibility
# gets the exact same scope check as every other employee field - the
# same 404-for-both-"missing"-and-"out-of-scope" treatment used
# everywhere else in this router (FLOW.md §13 case 12), so a client
# cannot learn anything about another client's employee by trying ids.


@router.get("/{employee_id}/photo")
def get_staff_photo(
    employee_id: uuid.UUID,
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> Response:
    employee = _require_visible_employee(db, scope, employee_id)
    if not employee.photo_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No photo available")

    # Defence-in-depth against SSRF: photo_url is BambooHR-sourced data, not
    # caller input, but a real BambooHR photo link is always https:// - this
    # rejects anything else (including a redirect landing on a non-https or
    # internal target) before this server ever makes the outbound request.
    if not employee.photo_url.lower().startswith("https://"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo unavailable")

    try:
        upstream = httpx.get(employee.photo_url, timeout=10.0, follow_redirects=True)
        if any(
            not str(resp.url).lower().startswith("https://") for resp in getattr(upstream, "history", ())
        ):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo unavailable")
        upstream.raise_for_status()
    except httpx.HTTPError:
        # A dead/expired upstream link is not "an error" the caller needs
        # to see - the frontend already falls back to initials on any
        # non-200 (same as a missing photo_url).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo unavailable") from None

    header_content_type = upstream.headers.get("content-type", "").split(";")[0].strip().lower()
    content_type = (
        header_content_type
        if header_content_type in ALLOWED_IMAGE_CONTENT_TYPES
        else sniff_image_content_type(upstream.content)
    )
    if content_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo unavailable")

    return Response(
        content=upstream.content,
        media_type=content_type,
        # Cached per-employee for a day - avoids re-fetching the same
        # photo from BambooHR on every render without needing a separate
        # server-side cache layer.
        headers={"Cache-Control": "private, max-age=86400"},
    )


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
            time_accrued=None if snapshot.time_accrued is None else float(snapshot.time_accrued),
            available_balance=None if snapshot.available_balance is None else float(snapshot.available_balance),
            time_scheduled=None if snapshot.time_scheduled is None else float(snapshot.time_scheduled),
            balance_effective_date=snapshot.balance_effective_date,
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
