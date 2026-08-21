import uuid
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import remove_empty_values
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_WIDE,
    STATUS_ACTIVE,
    EmployeeBPAssignment,
    UserClientAssignment,
)
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.employment_lifecycle import FUTURE_STARTER
from app.services.scope import Scope, _bamboo_client_manager_employee_ids, _team_scoped_employee_ids


def upsert_employee(db: Session, *, bamboo_employee_id: str, **fields: Any) -> tuple[Employee, bool]:
    """
    Idempotent upsert by bamboo_employee_id. Blank incoming fields never
    overwrite an existing value (FLOW.md §10) — a field present in a
    supporting source (directory/custom report) but blank for a given
    employee simply leaves the previously synced value untouched.
    """
    existing = db.query(Employee).filter(Employee.bamboo_employee_id == bamboo_employee_id).first()
    payload = remove_empty_values(fields)

    if existing:
        for key, value in payload.items():
            setattr(existing, key, value)
        db.flush()
        return existing, False

    employee = Employee(bamboo_employee_id=bamboo_employee_id, **payload)
    db.add(employee)
    db.flush()
    return employee, True


def visible_client_relationships_for_employee(
    db: Session, scope: Scope, employee_id: uuid.UUID
) -> list[tuple[uuid.UUID, str, bool, str, uuid.UUID]]:
    """
    The (client_id, client_name, is_internal_bench, classification,
    assignment_id) rows for this employee's CURRENT assignments that are
    within the caller's own scope (every current client if Portal Admin)
    — never a client the caller isn't authorized for (a Client A-only
    user must never learn Anna's Client B relationship, even when
    fetching Anna's own record because she's also visible to them via
    Client A). At most one row per client (Task 1's sync-time dedup fix
    guarantees at most one CURRENT assignment per (employee, client) pair
    - this was not always true historically, so DISTINCT is still applied
    as defense in depth). Ordered by client name for a stable "primary"
    pick. classification is the single source of truth
    (app/services/client_classification.py) consumers must display -
    never re-derive Dijital Team / Internal Bench from the client name.
    assignment_id is the row's own stable identity - used by the
    Assigned Team table (Task 5) as part of each row's key, and by the
    detail endpoint (Task 6) to scope a request to exactly one selected
    relationship.
    """
    query = (
        db.query(
            EmployeeClientAssignment.client_id,
            Client.name,
            Client.is_internal_bench,
            Client.classification,
            func.min(EmployeeClientAssignment.id),
        )
        .join(Client, Client.id == EmployeeClientAssignment.client_id)
        .filter(EmployeeClientAssignment.employee_id == employee_id, EmployeeClientAssignment.status == "CURRENT")
        .group_by(EmployeeClientAssignment.client_id, Client.name, Client.is_internal_bench, Client.classification)
    )
    if not scope.is_portal_admin:
        if not scope.visible_client_ids:
            return []
        query = query.filter(EmployeeClientAssignment.client_id.in_(scope.visible_client_ids))

    rows = query.order_by(Client.name).all()
    return [(row[0], row[1], row[2], row[3], row[4]) for row in rows]


def current_client_for_employee(
    db: Session, scope: Scope, employee_id: uuid.UUID
) -> tuple[uuid.UUID, str, bool, str] | tuple[None, None, bool, str]:
    """The deterministic 'primary' relationship for list/summary display - see the plural helper above."""
    relationships = visible_client_relationships_for_employee(db, scope, employee_id)
    if not relationships:
        return None, None, False, "external"
    client_id, client_name, is_bench, classification, _assignment_id = relationships[0]
    return client_id, client_name, is_bench, classification


def list_visible_employees(
    db: Session,
    scope: Scope,
    *,
    client_id_filter: uuid.UUID | None = None,
    search: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[Employee], int]:
    """
    Enforces scope server-side regardless of any caller-supplied filter
    (FLOW.md §4 rule 7, §13 case 3): a client_id_filter can only ever
    narrow the caller's own visible scope, never expand it. An
    out-of-scope filter yields an empty list, not an error, so scope
    cannot be probed by trial and error.

    Returns (rows_for_this_page, total_matching_count) so callers can
    build proper pagination without a second round trip.
    """
    if scope.is_portal_admin:
        query = db.query(Employee)
        if client_id_filter is not None:
            visible_ids = _current_employee_ids_for_client_admin(db, client_id_filter)
            query = query.filter(Employee.id.in_(visible_ids)) if visible_ids else query.filter(False)
    else:
        visible_ids = set(scope.visible_employee_ids)
        if client_id_filter is not None:
            if client_id_filter not in scope.visible_client_ids:
                return [], 0
            in_client = _current_employee_ids_for_client_admin(db, client_id_filter)
            visible_ids &= in_client

        if not visible_ids:
            return [], 0

        query = db.query(Employee).filter(Employee.id.in_(visible_ids))

    # Only the current, active operational roster - plus a confirmed
    # future starter (Task 4, Employee.employment_lifecycle_state ==
    # FUTURE_STARTER) - is ever listed. An employee BambooHR reports as
    # ordinary inactive/terminated/unknown never appears here, for
    # Portal Admin or anyone else (no "show inactive" escape hatch exists
    # or is requested). Employee.status is written in its canonical form
    # by the sync (app/services/employee_status.py), so the equality
    # check is exactly the shared active predicate; a future starter's
    # own status is deliberately NOT "Active" (see
    # app/services/employment_lifecycle.py), so it needs the explicit OR
    # here rather than being folded into that one equality check.
    query = query.filter(
        (Employee.status == ACTIVE_STATUS_CANONICAL) | (Employee.employment_lifecycle_state == FUTURE_STARTER)
    )

    if search:
        like = f"%{search.strip().lower()}%"
        from sqlalchemy import func, or_

        query = query.filter(
            or_(
                func.lower(Employee.display_name).like(like),
                func.lower(Employee.job_title).like(like),
                func.lower(Employee.work_email).like(like),
                # Company Employee Number - the business-facing identifier
                # (docs/BAMBOO_MAPPING.md). Employee Number is a string;
                # this LIKE match preserves leading zeros and exact-digit
                # searches exactly like every other text field here -
                # never cast to a number. bamboo_employee_id is
                # deliberately NOT searched here - a technical BambooHR
                # id is never a business-facing "Employee ID" search key.
                func.lower(Employee.employee_number).like(like),
            )
        )

    query = query.order_by(Employee.display_name)
    total = query.count()

    if limit is not None:
        query = query.limit(limit).offset(offset)
    elif offset:
        query = query.offset(offset)

    return query.all(), total


def _current_employee_ids_for_client_admin(db: Session, client_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        db.query(EmployeeClientAssignment.employee_id)
        .filter(EmployeeClientAssignment.client_id == client_id, EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    return {row[0] for row in rows}


def get_visible_employee(db: Session, scope: Scope, employee_id: uuid.UUID) -> Employee | None:
    """Returns None for a nonexistent id, an out-of-scope id, and an
    inactive employee's id - all three get identical treatment (FLOW.md
    §13 case 12), so an inactive team member's detail/photo/leave-balance/
    leave-request endpoints all 404 exactly like an id the caller was
    never authorized for."""
    if not scope.can_see_employee(employee_id):
        return None
    return (
        db.query(Employee)
        .filter(
            Employee.id == employee_id,
            (Employee.status == ACTIVE_STATUS_CANONICAL) | (Employee.employment_lifecycle_state == FUTURE_STARTER),
        )
        .first()
    )


def business_partner_name_for_employee(db: Session, employee_id: uuid.UUID) -> str | None:
    """The active Diji BP user's display name for this employee, if any (docs/CORE_UI_PARITY.md)."""
    row = (
        db.query(User.display_name)
        .join(EmployeeBPAssignment, EmployeeBPAssignment.user_id == User.id)
        .filter(EmployeeBPAssignment.employee_id == employee_id, EmployeeBPAssignment.status == STATUS_ACTIVE)
        .first()
    )
    return row[0] if row else None


def business_partner_email_for_employee(db: Session, employee_id: uuid.UUID) -> str | None:
    """The active Diji BP user's email for this employee, if any - kept as a
    separate query (not fused with the name lookup) so a caller needing
    only the name never pays for the extra column, matching this
    repository's existing one-concern-per-function style."""
    row = (
        db.query(User.email)
        .join(EmployeeBPAssignment, EmployeeBPAssignment.user_id == User.id)
        .filter(EmployeeBPAssignment.employee_id == employee_id, EmployeeBPAssignment.status == STATUS_ACTIVE)
        .first()
    )
    return row[0] if row else None


def client_managers_for_employee(
    db: Session, employee_id: uuid.UUID, *, visible_client_ids: list[uuid.UUID]
) -> list[dict]:
    """
    Every ACTIVE, admin-approved Client Manager (UserClientAssignment,
    assignment_type=CLIENT_MANAGER) whose relationship genuinely covers
    this employee, restricted to client ids the caller is already
    authorized to see (visible_client_ids MUST come from the caller's own
    scope-intersected client_relationships, never from the employee's raw,
    possibly out-of-scope assignments - see get_staff_detail).

    A CLIENT_WIDE manager always applies to every employee at that client.
    A TEAM_SCOPED manager applies only when this employee is actually a
    member of their team, via the same two sources compute_scope() itself
    uses for visibility (ManagerEmployeeAssignment UNION the BambooHR
    Client Details manager/email match) - reusing those helpers directly
    rather than re-deriving the rule, so this list can never disagree with
    what compute_scope() would itself grant.

    This is never inferred from the employee's Reports-To
    (manager_name/manager_email) fields - those are a wholly different
    relationship (see StaffDetail's own docstring) and are not consulted
    here at all.
    """
    if not visible_client_ids:
        return []

    assignments = (
        db.query(UserClientAssignment, User.display_name, User.email, Client.name)
        .join(User, User.id == UserClientAssignment.user_id)
        .join(Client, Client.id == UserClientAssignment.client_id)
        .filter(
            UserClientAssignment.assignment_type == CLIENT_MANAGER,
            UserClientAssignment.status == STATUS_ACTIVE,
            UserClientAssignment.client_id.in_(visible_client_ids),
        )
        .all()
    )

    results: list[dict] = []
    for assignment, manager_name, manager_email, client_name in assignments:
        if assignment.manager_scope == CLIENT_WIDE:
            applies = True
        else:
            manager_email_normalized = manager_email.strip().lower() if manager_email else ""
            team_ids = _team_scoped_employee_ids(db, assignment.id) | _bamboo_client_manager_employee_ids(
                db, email_normalized=manager_email_normalized, client_id=assignment.client_id
            )
            applies = employee_id in team_ids
        if not applies:
            continue
        results.append(
            {
                "user_id": assignment.user_id,
                "name": manager_name,
                "email": manager_email,
                "client_id": assignment.client_id,
                "client_name": client_name,
                "scope": assignment.manager_scope or CLIENT_WIDE,
            }
        )
    return results
