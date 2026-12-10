import uuid
from typing import Any

from sqlalchemy import func, true
from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import remove_empty_values
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.employment_lifecycle import FUTURE_STARTER
from app.services.scope import Scope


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
    # A derived Business Partner has zero visible_client_ids by design (see
    # scope.py's _apply_derived_grants) - their authorization is entirely
    # employee-level, so there is no "visible client" set to gate against
    # for their own employees. Show every one of a BP-derived employee's
    # CURRENT client assignments unfiltered; every other caller keeps the
    # existing visible_client_ids gate (prevents a Client-A-only user from
    # learning a shared employee's Client-B relationship).
    if not scope.is_portal_admin and employee_id not in scope.bp_derived_employee_ids:
        if not scope.visible_client_ids:
            return []
        query = query.filter(EmployeeClientAssignment.client_id.in_(scope.visible_client_ids))

    rows = query.order_by(Client.name).all()
    return [(row[0], row[1], row[2], row[3], row[4]) for row in rows]


def visible_client_relationships_for_employees(
    db: Session, scope: Scope, employee_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[uuid.UUID, str, bool, str, uuid.UUID]]]:
    """
    Batched form of visible_client_relationships_for_employee above - same
    filtering/scope semantics, same per-row shape, but one round trip for
    the whole employee_ids set instead of one query per employee (the
    /staff list endpoint previously called the singular function once per
    visible employee, an N+1 that dominated its response time for any
    non-trivial roster). Returns a dict keyed by employee_id; an
    employee_id with no visible CURRENT relationship is simply absent from
    the dict (never an empty-list entry) - callers use .get(id, []) the
    same way the singular function's empty-list return was already
    handled. Each employee's own list is ordered by client name, matching
    the singular function's ORDER BY Client.name exactly.
    """
    if not employee_ids:
        return {}

    def _base_query(ids: set[uuid.UUID]):
        return (
            db.query(
                EmployeeClientAssignment.employee_id,
                EmployeeClientAssignment.client_id,
                Client.name,
                Client.is_internal_bench,
                Client.classification,
                func.min(EmployeeClientAssignment.id),
            )
            .join(Client, Client.id == EmployeeClientAssignment.client_id)
            .filter(
                EmployeeClientAssignment.employee_id.in_(ids),
                EmployeeClientAssignment.status == "CURRENT",
            )
            .group_by(
                EmployeeClientAssignment.employee_id,
                EmployeeClientAssignment.client_id,
                Client.name,
                Client.is_internal_bench,
                Client.classification,
            )
        )

    rows: list[tuple] = []
    if scope.is_portal_admin:
        rows = _base_query(employee_ids).all()
    else:
        # Split: BP-derived employees get every CURRENT client assignment
        # unfiltered (a BP has no visible_client_ids to gate against - see
        # visible_client_relationships_for_employee's docstring above);
        # everyone else keeps the existing visible_client_ids gate.
        bp_only_ids = employee_ids & scope.bp_derived_employee_ids
        other_ids = employee_ids - scope.bp_derived_employee_ids
        if bp_only_ids:
            rows += _base_query(bp_only_ids).all()
        if other_ids and scope.visible_client_ids:
            rows += _base_query(other_ids).filter(
                EmployeeClientAssignment.client_id.in_(scope.visible_client_ids)
            ).all()

    result: dict[uuid.UUID, list[tuple[uuid.UUID, str, bool, str, uuid.UUID]]] = {}
    for employee_id, client_id, client_name, is_bench, classification, assignment_id in rows:
        result.setdefault(employee_id, []).append(
            (client_id, client_name, is_bench, classification, assignment_id)
        )
    for employee_id in result:
        result[employee_id].sort(key=lambda row: row[1])
    return result


def distinct_current_client_ids_for_employees(db: Session, employee_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """
    Distinct client ids with at least one CURRENT employee-client
    assignment among the given employees - no scope/client-visibility
    filtering of its own (the caller passes an already-authorized
    employee id set, e.g. Scope.visible_employee_ids). Used for a
    Business Partner's dashboard "represented clients" metric
    (app/api/v1/me.py) - contextual visibility derived purely through the
    BP's own employee-level grants, never a client-level authorization
    grant in its own right (Internal Bench is included here exactly like
    any other client - this is display context, not a client_relationships
    entry or a visible_client_ids addition).
    """
    if not employee_ids:
        return set()
    rows = (
        db.query(EmployeeClientAssignment.client_id)
        .filter(
            EmployeeClientAssignment.employee_id.in_(employee_ids),
            EmployeeClientAssignment.status == "CURRENT",
        )
        .distinct()
        .all()
    )
    return {row[0] for row in rows}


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
        if scope.excluded_employee_ids:
            # v2.28.0 (CP-02): Back of House exclusion for an ordinary administrator.
            query = query.filter(Employee.id.notin_(scope.excluded_employee_ids))
    else:
        visible_ids = set(scope.visible_employee_ids) - scope.excluded_employee_ids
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
                # display_name is the rendered, preferred-aware name (so a
                # search for the shown "Maddie Weeriyasinghe" matches);
                # first_name / last_name / preferred_name are searched
                # explicitly so a person shown by their Preferred Name is
                # still discoverable by their legal first name, legal last
                # name and full legal name, and vice versa.
                func.lower(Employee.display_name).like(like),
                func.lower(Employee.first_name).like(like),
                func.lower(Employee.last_name).like(like),
                func.lower(Employee.preferred_name).like(like),
                func.lower(Employee.job_title).like(like),
                func.lower(Employee.work_email).like(like),
                # Company Employee Number - the business-facing identifier
                # (docs/integrations/bamboohr/BAMBOO_MAPPING.md). Employee Number is a string;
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


def client_managers_for_client(db: Session, client_id: uuid.UUID) -> list["ClientManager"]:
    """
    Every ACTIVE BambooHR-sourced Client Manager contact for this one
    client (app/models/client_manager.py's ClientManager table -
    populated by app/services/sync/stages.py's
    sync_employee_client_assignments_stage from the authoritative Client
    Details "Manager name/email/phone" fields, including multi-value
    fields - see app/integrations/bamboo/client_manager_parsing.py).

    The caller (get_staff_detail) MUST pass a client_id already validated
    against the requesting user's own authorized scope (the same client_id
    resolved for the selected employee-client assignment) - this function
    performs no authorization check of its own, exactly like every other
    plain-client_id-filter repository query in this module. Never reads
    from employee_client_assignments (those columns were removed - schema
    cleanup) and never inferred from Employee.manager_name/manager_email
    (a wholly different relationship - see StaffDetail's own docstring).
    """
    return (
        db.query(ClientManager)
        .filter(ClientManager.client_id == client_id, ClientManager.is_active == true())
        .order_by(ClientManager.manager_name, ClientManager.manager_email)
        .all()
    )


def client_managers_for_employee_client(
    db: Session, employee_id: uuid.UUID, client_id: uuid.UUID
) -> list["ClientManager"]:
    """
    The ACTIVE Client Manager contact(s) linked to THIS employee's CURRENT
    assignment(s) at THIS client, via the employee_client_assignment_managers
    junction (is_current links only) - the per-employee relationship, not
    client_managers_for_client's client-wide list. This is what the Assigned
    Team detail panel's "Assigned Client Manager(s)" section shows: only the
    manager(s) actually attached to the selected employee, never every
    manager registered for the client.

    Aggregates across every CURRENT employee_client_assignment for the
    (employee, client) pair and returns each distinct manager once, so the
    result is deterministic even in the transient state where sync has not
    yet deduped a doubled CURRENT assignment
    (app/services/sync/stages.py::_dedupe_current_assignments_by_client).

    The caller (get_staff_detail) passes an employee_id and client_id it has
    already validated against the requesting user's authorized scope, so this
    performs no authorization check of its own, exactly like every other
    plain-filter repository query in this module. Ordered by manager_name,
    manager_email for stable, deterministic output.
    """
    return (
        db.query(ClientManager)
        .join(
            EmployeeClientAssignmentManager,
            EmployeeClientAssignmentManager.client_manager_id == ClientManager.id,
        )
        .join(
            EmployeeClientAssignment,
            EmployeeClientAssignment.id == EmployeeClientAssignmentManager.employee_client_assignment_id,
        )
        .filter(
            EmployeeClientAssignment.employee_id == employee_id,
            EmployeeClientAssignment.client_id == client_id,
            EmployeeClientAssignment.status == "CURRENT",
            EmployeeClientAssignmentManager.is_current == true(),
            ClientManager.is_active == true(),
        )
        .order_by(ClientManager.manager_name, ClientManager.manager_email)
        .distinct()
        .all()
    )
