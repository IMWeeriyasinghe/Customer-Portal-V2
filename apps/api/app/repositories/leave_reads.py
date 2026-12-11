import uuid
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.scope import Scope


def list_leave_balances_for_employee(
    db: Session, employee_id: uuid.UUID
) -> list[tuple[LeaveBalanceSnapshot, str]]:
    """
    Current balance only - the LATEST as_of_date snapshot per leave type,
    never every historical snapshot a re-sync has ever produced (a
    balance snapshot is taken on each sync run; showing all of them here
    would duplicate the same leave type once per sync day - the same
    "latest per type" rule already applied to the team-wide Leave
    dashboard's bulk endpoint).
    """
    latest_dates = (
        db.query(
            LeaveBalanceSnapshot.leave_type_id.label("leave_type_id"),
            func.max(LeaveBalanceSnapshot.as_of_date).label("as_of_date"),
        )
        .filter(LeaveBalanceSnapshot.employee_id == employee_id)
        .group_by(LeaveBalanceSnapshot.leave_type_id)
        .subquery()
    )
    rows = (
        db.query(LeaveBalanceSnapshot, LeaveType.name)
        .join(LeaveType, LeaveType.id == LeaveBalanceSnapshot.leave_type_id)
        .join(
            latest_dates,
            (LeaveBalanceSnapshot.leave_type_id == latest_dates.c.leave_type_id)
            & (LeaveBalanceSnapshot.as_of_date == latest_dates.c.as_of_date),
        )
        .filter(LeaveBalanceSnapshot.employee_id == employee_id)
        .order_by(LeaveBalanceSnapshot.as_of_date.desc())
        .all()
    )
    return rows


def list_leave_requests_for_employee(db: Session, employee_id: uuid.UUID) -> list[tuple[LeaveRequest, str]]:
    rows = (
        db.query(LeaveRequest, LeaveType.name)
        .join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .filter(LeaveRequest.employee_id == employee_id)
        .order_by(LeaveRequest.start_date.desc())
        .all()
    )
    return rows


def _scoped_employee_ids(scope: Scope, db: Session) -> set[uuid.UUID] | None:
    """None means 'no employee-id restriction' (Portal Admin) - every other caller gets an explicit id set."""
    if scope.is_portal_admin:
        if not scope.excluded_employee_ids:
            return None
        # v2.28.0 (CP-02): an ordinary administrator still never sees Back
        # of House employees' leave - every employee except the excluded.
        all_ids = {row[0] for row in db.query(Employee.id).all()}
        return all_ids - scope.excluded_employee_ids
    return set(scope.visible_employee_ids) - scope.excluded_employee_ids


def list_current_team_balances(
    db: Session, scope: Scope
) -> list[
    tuple[
        uuid.UUID, str, str, str, str, str, str, bool, str | None, float | None, float | None, str | None,
        date | None, float | None, float | None, float | None, date | None,
    ]
]:
    """
    Employee-driven (not snapshot-driven, v2.12.1): every in-scope ACTIVE
    employee gets at least one row, even when they have no
    LeaveBalanceSnapshot at all - mirroring list_visible_employees()
    (Assigned Team), which never requires leave data to show an employee.
    A snapshot-driven INNER JOIN previously made an otherwise-visible
    employee vanish from this dashboard whenever BambooHR's "Portal Leave
    Balance Sync" custom report (keyed by Employee Number) couldn't resolve
    them - confirmed live for two real, in-scope, multi-current-client
    employees who both have a blank Employee Number but DO have real
    LeaveRequest history, so they were never actually "no data", just
    invisible to this one query's INNER JOIN. leave_type_name/balance/
    used_year_to_date/units are None (never a fabricated 0) for an
    employee with no snapshot - the caller renders this as "No leave
    balance available", never as a real zero balance.

    One row per (employee, leave_type) at each employee's LATEST as_of_date
    (docs/qa/CORE_UI_PARITY.md "Leave Management Dashboard" - the Team
    Balances table shows current balances, not the full historical
    snapshot series that per-employee leave-requests/-balances keeps).

    Returns (employee_id, employee_number, display_name, first_name,
    last_name, preferred_name, work_email, has_photo, leave_type_name,
    balance, used_year_to_date, units, as_of_date, time_accrued,
    available_balance, time_scheduled, balance_effective_date) - the
    accrual fields are BambooHR's own values, None when not supplied
    (Adjustments is deliberately not returned - internal only).
    employee_number is the business Employee
    Number (BambooHR "employeeNumber") - the user-facing "Employee ID" -
    never confused with employee_id (the platform UUID, used for routing
    only). display_name/first_name/last_name/work_email are returned
    separately (not pre-merged) because display_name is blank for some
    real employees; the caller applies the single shared fallback
    (app/services/display_name.py's resolve_display_name), the same one
    staff.py and Admin pickers use. has_photo mirrors staff.py's own
    has_photo derivation (bool(photo_url)) so Leave's team-member avatars
    go through the exact same authenticated photo proxy.

    Client is deliberately NOT resolved here - LeaveBalanceSnapshot.client_id
    is a denormalized copy captured at sync time and can go stale/null after
    a transient BambooHR fetch failure. The caller resolves each employee's
    CURRENT client relationship(s) via
    app.repositories.employees.visible_client_relationships_for_employees,
    the same authoritative, scope-correct source Assigned Team uses.
    """
    employee_ids = _scoped_employee_ids(scope, db)
    if employee_ids is not None and not employee_ids:
        return []

    latest_dates = db.query(
        LeaveBalanceSnapshot.employee_id.label("employee_id"),
        LeaveBalanceSnapshot.leave_type_id.label("leave_type_id"),
        func.max(LeaveBalanceSnapshot.as_of_date).label("as_of_date"),
    ).group_by(LeaveBalanceSnapshot.employee_id, LeaveBalanceSnapshot.leave_type_id)
    if employee_ids is not None:
        latest_dates = latest_dates.filter(LeaveBalanceSnapshot.employee_id.in_(employee_ids))
    latest_dates = latest_dates.subquery()

    query = (
        db.query(
            Employee.id,
            Employee.employee_number,
            Employee.display_name,
            Employee.first_name,
            Employee.last_name,
            Employee.preferred_name,
            Employee.work_email,
            Employee.photo_url,
            LeaveType.name,
            LeaveBalanceSnapshot.balance,
            LeaveBalanceSnapshot.used_year_to_date,
            LeaveBalanceSnapshot.units,
            LeaveBalanceSnapshot.as_of_date,
            LeaveBalanceSnapshot.time_accrued,
            LeaveBalanceSnapshot.available_balance,
            LeaveBalanceSnapshot.time_scheduled,
            LeaveBalanceSnapshot.balance_effective_date,
        )
        .outerjoin(
            latest_dates,
            latest_dates.c.employee_id == Employee.id,
        )
        .outerjoin(
            LeaveBalanceSnapshot,
            (LeaveBalanceSnapshot.employee_id == latest_dates.c.employee_id)
            & (LeaveBalanceSnapshot.leave_type_id == latest_dates.c.leave_type_id)
            & (LeaveBalanceSnapshot.as_of_date == latest_dates.c.as_of_date),
        )
        .outerjoin(LeaveType, LeaveType.id == LeaveBalanceSnapshot.leave_type_id)
        # Team-facing operational view: an inactive team member's historical
        # balance rows still exist (never deleted), but they don't appear
        # in this bulk dashboard listing - same "active only" rule as
        # Assigned Team.
        .filter(Employee.status == ACTIVE_STATUS_CANONICAL)
    )
    if employee_ids is not None:
        query = query.filter(Employee.id.in_(employee_ids))

    return query.order_by(Employee.display_name).all()


def list_scoped_leave_requests(
    db: Session, scope: Scope, *, since: date | None = None
) -> list[
    tuple[
        uuid.UUID, str, str, str, str, str, str, bool, str, LeaveRequest,
    ]
]:
    """
    Every leave request the caller may see, across every employee in
    scope - one bulk query, no per-employee round trips (docs/
    CORE_UI_PARITY.md "Leave Management Dashboard": legacy fetches this
    once, server-side, then aggregates client-side; V2 does the same,
    just via one HTTP round trip instead of Liquid/FetchXML).

    `since`, when given, bounds the result to requests starting on or
    after that date (see the /leave/recent-requests endpoint's default
    recent-window behavior) - an ever-growing history otherwise means an
    ever-growing single-response payload (confirmed live: 880KB, several
    seconds) with no way to shrink it back down.

    Returns (employee_id, employee_number, display_name, first_name,
    last_name, preferred_name, work_email, has_photo, leave_type_name,
    request) - see list_current_team_balances() for why the
    name/photo/number/email fields are separate, and for why client
    resolution is deliberately not part of this query (the caller joins
    in each employee's CURRENT client relationship(s) separately, via
    app.repositories.employees.visible_client_relationships_for_employees).
    """
    employee_ids = _scoped_employee_ids(scope, db)
    if employee_ids is not None and not employee_ids:
        return []

    query = (
        db.query(
            Employee.id,
            Employee.employee_number,
            Employee.display_name,
            Employee.first_name,
            Employee.last_name,
            Employee.preferred_name,
            Employee.work_email,
            Employee.photo_url,
            LeaveType.name,
            LeaveRequest,
        )
        .join(Employee, Employee.id == LeaveRequest.employee_id)
        .join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .filter(Employee.status == ACTIVE_STATUS_CANONICAL)
    )
    if employee_ids is not None:
        query = query.filter(LeaveRequest.employee_id.in_(employee_ids))
    if since is not None:
        query = query.filter(LeaveRequest.start_date >= since)

    return query.order_by(LeaveRequest.start_date.desc()).all()
