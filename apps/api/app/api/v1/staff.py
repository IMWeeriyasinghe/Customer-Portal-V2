import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_scope
from app.core.db import get_db
from app.repositories.employees import (
    business_partner_name_for_employee,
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
        mobile_phone=employee.mobile_phone,
        date_of_birth=employee.date_of_birth,
        has_photo=bool(employee.photo_url),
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
        mobile_phone=employee.mobile_phone,
        date_of_birth=employee.date_of_birth,
        has_photo=bool(employee.photo_url),
        client_relationships=relationships,
        first_name=employee.first_name,
        last_name=employee.last_name,
        work_email=employee.work_email,
        hire_date=employee.hire_date,
        work_pattern=employee.work_pattern,
        public_holiday_calendar=employee.public_holiday_calendar,
        business_partner_name=business_partner_name_for_employee(db, employee.id),
    )


def _require_visible_employee(db: Session, scope: Scope, employee_id: uuid.UUID):
    employee = get_visible_employee(db, scope, employee_id)
    if not employee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return employee


# BambooHR photoUrl values seen in practice are simple https:// image
# links (never something requiring our API key - see
# docs/CORE_UI_PARITY.md "Assigned Team" photo investigation). This proxy
# exists so the browser never fetches a third-party URL directly (no
# referrer/URL leakage of who's looking at whom) and so photo visibility
# gets the exact same scope check as every other employee field - the
# same 404-for-both-"missing"-and-"out-of-scope" treatment used
# everywhere else in this router (FLOW.md §13 case 12), so a client
# cannot learn anything about another client's employee by trying ids.
_ALLOWED_PHOTO_CONTENT_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


def _sniff_image_content_type(body: bytes) -> str | None:
    """
    BambooHR's photo CDN serves real photos as generic
    application/octet-stream (confirmed against the live tenant during
    this pass) - the upstream Content-Type header cannot be trusted, so
    the actual bytes are sniffed via each format's magic number instead.
    Returns None if the body isn't a recognized image at all.
    """
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.get("/{employee_id}/photo")
def get_staff_photo(
    employee_id: uuid.UUID,
    scope: Scope = Depends(get_scope),
    db: Session = Depends(get_db),
) -> Response:
    employee = _require_visible_employee(db, scope, employee_id)
    if not employee.photo_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No photo available")

    try:
        upstream = httpx.get(employee.photo_url, timeout=10.0, follow_redirects=True)
        upstream.raise_for_status()
    except httpx.HTTPError:
        # A dead/expired upstream link is not "an error" the caller needs
        # to see - the frontend already falls back to initials on any
        # non-200 (same as a missing photo_url).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo unavailable") from None

    header_content_type = upstream.headers.get("content-type", "").split(";")[0].strip().lower()
    content_type = (
        header_content_type
        if header_content_type in _ALLOWED_PHOTO_CONTENT_TYPES
        else _sniff_image_content_type(upstream.content)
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
