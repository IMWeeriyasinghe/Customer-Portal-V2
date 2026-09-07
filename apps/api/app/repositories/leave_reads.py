import uuid
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.client import Client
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
        return None
    return set(scope.visible_employee_ids)


def list_current_team_balances(
    db: Session, scope: Scope
) -> list[
    tuple[
        uuid.UUID, str, str, str, str, str, str, bool, uuid.UUID | None, str | None,
        bool, str, str, float, float, str,
    ]
]:
    """
    One row per (employee, leave_type) at each employee's LATEST as_of_date
    only (docs/CORE_UI_PARITY.md "Leave Management Dashboard" - the Team
    Balances table shows current balances, not the full historical
    snapshot series that per-employee leave-requests/-balances keeps).

    Returns (employee_id, employee_number, display_name, first_name,
    last_name, preferred_name, work_email, has_photo, client_id,
    client_name, is_internal_bench, classification, leave_type_name,
    balance, used_year_to_date, units) - employee_number is the business Employee
    Number (BambooHR "employeeNumber") - the user-facing "Employee ID" -
    never confused with employee_id (the platform UUID, used for routing
    only). display_name/first_name/last_name/work_email are returned
    separately (not pre-merged) because display_name is blank for some
    real employees; the caller applies the single shared fallback
    (app/services/display_name.py's resolve_display_name), the same one
    staff.py and Admin pickers use. has_photo mirrors staff.py's own
    has_photo derivation (bool(photo_url)) so Leave's team-member avatars
    go through the exact same authenticated photo proxy. classification
    is the single source of truth (app/services/client_classification.py).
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
            Client.id,
            Client.name,
            Client.is_internal_bench,
            Client.classification,
            LeaveType.name,
            LeaveBalanceSnapshot.balance,
            LeaveBalanceSnapshot.used_year_to_date,
            LeaveBalanceSnapshot.units,
        )
        .join(
            latest_dates,
            (LeaveBalanceSnapshot.employee_id == latest_dates.c.employee_id)
            & (LeaveBalanceSnapshot.leave_type_id == latest_dates.c.leave_type_id)
            & (LeaveBalanceSnapshot.as_of_date == latest_dates.c.as_of_date),
        )
        .join(Employee, Employee.id == LeaveBalanceSnapshot.employee_id)
        .join(LeaveType, LeaveType.id == LeaveBalanceSnapshot.leave_type_id)
        .outerjoin(Client, Client.id == LeaveBalanceSnapshot.client_id)
        # Team-facing operational view: an inactive team member's historical
        # balance rows still exist (never deleted), but they don't appear
        # in this bulk dashboard listing - same "active only" rule as
        # Assigned Team.
        .filter(Employee.status == ACTIVE_STATUS_CANONICAL)
    )
    if not scope.is_portal_admin:
        # Defense in depth: a snapshot's own client_id (when set) must also
        # be one the caller can see, even though employee-level scoping
        # already implies this in practice. A derived Business Partner has
        # zero visible_client_ids by design (scope.py's _apply_derived_grants)
        # - their authorization is entirely employee-level, so this
        # client-based check must not apply to their own scoped employees'
        # rows (it would otherwise blank out all of their leave data even
        # though the employee-level filter above already authorized it).
        visible_clients = scope.visible_client_ids
        query = query.filter(
            (LeaveBalanceSnapshot.client_id.is_(None))
            | (LeaveBalanceSnapshot.client_id.in_(visible_clients))
            | (LeaveBalanceSnapshot.employee_id.in_(scope.bp_derived_employee_ids))
        )

    return query.order_by(Employee.display_name).all()


def list_scoped_leave_requests(
    db: Session, scope: Scope, *, since: date | None = None
) -> list[
    tuple[
        uuid.UUID, str, str, str, str, str, str, bool, uuid.UUID | None, str | None,
        bool, str, str, LeaveRequest,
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
    last_name, preferred_name, work_email, has_photo, client_id,
    client_name, is_internal_bench, classification, leave_type_name,
    request) - see list_current_team_balances() for why the
    name/photo/number/email fields are separate.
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
            Client.id,
            Client.name,
            Client.is_internal_bench,
            Client.classification,
            LeaveType.name,
            LeaveRequest,
        )
        .join(Employee, Employee.id == LeaveRequest.employee_id)
        .join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id)
        .outerjoin(Client, Client.id == LeaveRequest.client_id)
        .filter(Employee.status == ACTIVE_STATUS_CANONICAL)
    )
    if employee_ids is not None:
        query = query.filter(LeaveRequest.employee_id.in_(employee_ids))
    if not scope.is_portal_admin:
        # See list_current_team_balances' identical comment: a derived
        # Business Partner has no visible_client_ids, so this client-based
        # defense-in-depth must not blank out their own scoped employees'
        # requests.
        query = query.filter(
            (LeaveRequest.client_id.is_(None))
            | (LeaveRequest.client_id.in_(scope.visible_client_ids))
            | (LeaveRequest.employee_id.in_(scope.bp_derived_employee_ids))
        )
    if since is not None:
        query = query.filter(LeaveRequest.start_date >= since)

    return query.order_by(LeaveRequest.start_date.desc()).all()
