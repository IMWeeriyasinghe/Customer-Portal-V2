"""
BambooHR Team Defaults with Portal Add/Hide Overrides - repository layer.

Centralizes every validation the spec requires for hide/restore so the
admin API route stays a thin HTTP adapter (mirrors
app/repositories/manager_employee_assignments.py's existing pattern for
add/remove).
"""
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.models.assignment import CLIENT_MANAGER, TEAM_SCOPED, ManagerEmployeeAssignment, UserClientAssignment
from app.models.assignment import STATUS_ACTIVE as MANAGER_STATUS_ACTIVE
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.team_member_override import (
    EXCLUSION_STATUS_ACTIVE,
    EXCLUSION_STATUS_RESTORED,
    TeamMemberExclusion,
)
from app.models.user import User


class NotTeamScopedError(Exception):
    """The target UserClientAssignment is not a TEAM_SCOPED Client Manager relationship."""


class CrossClientValidationError(Exception):
    """The employee's current client does not match the manager's client."""


class InactiveEmployeeError(Exception):
    pass


class InactiveClientError(Exception):
    pass


class PortalOnlyMemberError(Exception):
    """
    The employee is visible to this manager ONLY through a portal addition
    (no BambooHR-derived relationship exists) - Hide is reserved for a
    BambooHR-derived (or BambooHR + portal-added, i.e. dual-source)
    relationship. A portal-only member must be removed via the existing
    ManagerEmployeeAssignment removal workflow (PATCH
    /manager-employee-assignments/{id} status=REVOKED) instead, since
    there is no BambooHR relationship for a hide/restore to act on.
    """


def _require_team_scoped_manager_assignment(
    db: Session, user_client_assignment_id: uuid.UUID
) -> UserClientAssignment:
    assignment = (
        db.query(UserClientAssignment).filter(UserClientAssignment.id == user_client_assignment_id).first()
    )
    if not assignment:
        raise ValueError("user_client_assignment not found")
    if assignment.assignment_type != CLIENT_MANAGER or assignment.manager_scope != TEAM_SCOPED:
        # Client-wide managers, Client Users and Diji CS are explicitly out
        # of scope for this feature (Scope boundaries §8) - never mutated
        # through these endpoints.
        raise NotTeamScopedError("Only a Team-scoped Client Manager relationship can have portal overrides")
    return assignment


def _require_active_employee_same_client(db: Session, employee_id: uuid.UUID, client_id: uuid.UUID) -> Employee:
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee or employee.status != "Active":
        raise InactiveEmployeeError("Employee is not active")

    client = db.query(Client).filter(Client.id == client_id, Client.is_active == true()).first()
    if not client:
        raise InactiveClientError("Client is not active")

    employee_client = (
        db.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.employee_id == employee_id, EmployeeClientAssignment.status == "CURRENT")
        .first()
    )
    if not employee_client or employee_client.client_id != client_id:
        raise CrossClientValidationError(
            "Employee is not currently assigned to the same client as this manager relationship"
        )
    return employee


def _is_bamboo_derived(db: Session, *, assignment: UserClientAssignment, employee_id: uuid.UUID) -> bool:
    manager = db.query(User).filter(User.id == assignment.user_id).first()
    email_normalized = manager.email_normalized if manager else ""
    return employee_id in _bamboo_employee_ids(
        db, email_normalized=email_normalized, client_id=assignment.client_id
    )


def hide_team_member(
    db: Session,
    *,
    user_client_assignment_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    reason: str | None = None,
) -> tuple[TeamMemberExclusion, bool]:
    """
    Creates (or reactivates) an ACTIVE exclusion for this one manager
    relationship / employee pair. Idempotent: re-hiding an already-hidden
    employee returns the existing row with created=False rather than
    erroring or duplicating.

    Hide is reserved for a relationship that BambooHR actually supplies -
    BambooHR-only or dual-source (BambooHR + portal-added). A portal-only
    member has no BambooHR relationship for an exclusion to act on and
    must be removed via the existing ManagerEmployeeAssignment removal
    workflow instead (see PortalOnlyMemberError). This check is enforced
    server-side regardless of what the frontend shows.
    """
    assignment = _require_team_scoped_manager_assignment(db, user_client_assignment_id)
    _require_active_employee_same_client(db, employee_id, assignment.client_id)

    existing = (
        db.query(TeamMemberExclusion)
        .filter(
            TeamMemberExclusion.user_client_assignment_id == user_client_assignment_id,
            TeamMemberExclusion.employee_id == employee_id,
        )
        .first()
    )
    if existing and existing.status == EXCLUSION_STATUS_ACTIVE:
        # Idempotent: an already-hidden relationship stays hidden without
        # re-checking its current source mix (it was valid when hidden;
        # BambooHR churn while hidden must never silently un-hide it, and
        # restore is the only path back - see Required behaviour §3/§6).
        return existing, False

    if not _is_bamboo_derived(db, assignment=assignment, employee_id=employee_id):
        raise PortalOnlyMemberError(
            "This employee is visible only through a portal addition. Remove the portal-added relationship "
            "instead of hiding it - Hide only applies to a BambooHR-derived relationship."
        )

    if existing:
        # Previously restored - reactivate the SAME row (history-preserving
        # single-row-per-pair model; see model docstring) rather than
        # inserting a second row, which the unique constraint would reject
        # anyway.
        existing.status = EXCLUSION_STATUS_ACTIVE
        existing.reason = reason
        existing.created_by_user_id = actor_user_id
        existing.restored_by_user_id = None
        existing.restored_at = None
        db.commit()
        db.refresh(existing)
        return existing, True

    row = TeamMemberExclusion(
        user_client_assignment_id=user_client_assignment_id,
        employee_id=employee_id,
        status=EXCLUSION_STATUS_ACTIVE,
        reason=reason,
        created_by_user_id=actor_user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, True


def restore_team_member(
    db: Session, *, exclusion_id: uuid.UUID, actor_user_id: uuid.UUID
) -> TeamMemberExclusion | None:
    """Idempotent: restoring an already-restored row is a no-op that returns the row unchanged."""
    row = db.query(TeamMemberExclusion).filter(TeamMemberExclusion.id == exclusion_id).first()
    if not row:
        return None
    if row.status == EXCLUSION_STATUS_ACTIVE:
        row.status = EXCLUSION_STATUS_RESTORED
        row.restored_by_user_id = actor_user_id
        row.restored_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
    return row


@dataclass
class EffectiveTeamMember:
    employee_id: uuid.UUID
    in_bamboo: bool
    portal_added: bool
    portal_added_assignment_id: uuid.UUID | None
    hidden: bool
    exclusion_id: uuid.UUID | None
    effective_visible: bool
    source_label: str


def _bamboo_employee_ids(db: Session, *, email_normalized: str, client_id: uuid.UUID) -> set[uuid.UUID]:
    if not email_normalized:
        return set()
    rows = (
        db.query(EmployeeClientAssignment.employee_id)
        .join(
            EmployeeClientAssignmentManager,
            EmployeeClientAssignmentManager.employee_client_assignment_id == EmployeeClientAssignment.id,
        )
        .join(ClientManager, ClientManager.id == EmployeeClientAssignmentManager.client_manager_id)
        .filter(
            ClientManager.client_id == client_id,
            ClientManager.manager_email_normalized == email_normalized,
            ClientManager.is_active == true(),
            EmployeeClientAssignmentManager.is_current == true(),
            EmployeeClientAssignment.status == "CURRENT",
        )
        .all()
    )
    return {row[0] for row in rows}


def list_effective_team(
    db: Session, *, user_client_assignment_id: uuid.UUID
) -> list[EffectiveTeamMember]:
    """
    The full roster for one Team-scoped Client Manager relationship,
    including hidden members (so the admin UI can offer "Restore"), with
    enough per-row state for the UI to show a clear source label.
    Centralizes exactly the same union/subtraction arithmetic as
    app/services/scope.py's TEAM_SCOPED branch, so this admin view and the
    real effective-scope calculation never disagree.
    """
    assignment = _require_team_scoped_manager_assignment(db, user_client_assignment_id)
    manager = db.query(User).filter(User.id == assignment.user_id).first()
    email_normalized = manager.email_normalized if manager else ""

    bamboo_ids = _bamboo_employee_ids(db, email_normalized=email_normalized, client_id=assignment.client_id)

    portal_rows = (
        db.query(ManagerEmployeeAssignment)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == user_client_assignment_id,
            ManagerEmployeeAssignment.status == MANAGER_STATUS_ACTIVE,
        )
        .all()
    )
    portal_added_map = {row.employee_id: row.id for row in portal_rows}

    exclusion_rows = (
        db.query(TeamMemberExclusion)
        .filter(
            TeamMemberExclusion.user_client_assignment_id == user_client_assignment_id,
            TeamMemberExclusion.status == EXCLUSION_STATUS_ACTIVE,
        )
        .all()
    )
    hidden_map = {row.employee_id: row.id for row in exclusion_rows}

    all_employee_ids = bamboo_ids | set(portal_added_map) | set(hidden_map)

    result: list[EffectiveTeamMember] = []
    for employee_id in all_employee_ids:
        in_bamboo = employee_id in bamboo_ids
        portal_added = employee_id in portal_added_map
        hidden = employee_id in hidden_map
        effective_visible = (in_bamboo or portal_added) and not hidden

        if hidden:
            label = "Hidden by portal"
        elif in_bamboo and portal_added:
            label = "BambooHR + Portal added"
        elif portal_added:
            label = "Portal added"
        else:
            label = "BambooHR default"

        result.append(
            EffectiveTeamMember(
                employee_id=employee_id,
                in_bamboo=in_bamboo,
                portal_added=portal_added,
                portal_added_assignment_id=portal_added_map.get(employee_id),
                hidden=hidden,
                exclusion_id=hidden_map.get(employee_id),
                effective_visible=effective_visible,
                source_label=label,
            )
        )
    return result
