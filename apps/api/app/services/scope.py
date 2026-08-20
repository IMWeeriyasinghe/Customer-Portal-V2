"""
Centralized authorization scope calculation (FLOW.md §5, Gate 2).

This is the single source of truth for "what can this user see" — every
protected endpoint must go through compute_scope() rather than repeating
its own scope logic. Fail-closed throughout:
  - no active relationship => empty scope, never global data.
  - a team-scoped manager with no team members sees zero employees, never
    the whole client.
  - an inactive/revoked relationship contributes nothing.
  - a client identifier supplied by the caller never expands the
    authenticated scope — every set here is computed only from the
    caller's own active relationships.
"""
import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    STATUS_ACTIVE,
    EmployeeBPAssignment,
    ManagerEmployeeAssignment,
    UserClientAssignment,
)
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.user import User


@dataclass
class ClientRelationship:
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None


@dataclass
class Scope:
    user_id: uuid.UUID
    is_portal_admin: bool
    client_relationships: list[ClientRelationship] = field(default_factory=list)
    visible_client_ids: set[uuid.UUID] = field(default_factory=set)
    visible_employee_ids: set[uuid.UUID] = field(default_factory=set)

    def can_see_client(self, client_id: uuid.UUID) -> bool:
        return self.is_portal_admin or client_id in self.visible_client_ids

    def can_see_employee(self, employee_id: uuid.UUID) -> bool:
        return self.is_portal_admin or employee_id in self.visible_employee_ids


def compute_scope(db: Session, user: User) -> Scope:
    scope = Scope(user_id=user.id, is_portal_admin=user.is_portal_admin)

    if user.is_portal_admin:
        # Global access; still explicitly computed (not "everything by
        # default") so admin-only behaviour stays a deliberate, auditable
        # code path rather than an absence of a check.
        return scope

    active_assignments = (
        db.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == user.id, UserClientAssignment.status == STATUS_ACTIVE)
        .all()
    )

    bench_client_ids = _internal_bench_client_ids(db)

    for assignment in active_assignments:
        # Internal Bench is never ordinary-external-client visibility:
        # CLIENT_USER and CLIENT_MANAGER are the external, client-side
        # roles, and must never see a bench-flagged client even if a
        # relationship to it somehow exists (defense in depth - an admin
        # should never grant this, but authorization must not depend on
        # that alone). This relationship is skipped entirely, including
        # from client_relationships, so a blocked grant is not even
        # observable via /api/v1/me. DIJI_CS is an internal Dijital Team
        # role and is unaffected by this check.
        is_external_role = assignment.assignment_type in (CLIENT_USER, CLIENT_MANAGER)
        if is_external_role and assignment.client_id in bench_client_ids:
            continue

        scope.client_relationships.append(
            ClientRelationship(
                client_id=assignment.client_id,
                assignment_type=assignment.assignment_type,
                manager_scope=assignment.manager_scope,
            )
        )

        if assignment.assignment_type in (CLIENT_USER, DIJI_CS):
            scope.visible_client_ids.add(assignment.client_id)
            scope.visible_employee_ids |= _current_employee_ids_for_client(db, assignment.client_id)

        elif assignment.assignment_type == CLIENT_MANAGER:
            if assignment.manager_scope == CLIENT_WIDE:
                scope.visible_client_ids.add(assignment.client_id)
                scope.visible_employee_ids |= _current_employee_ids_for_client(db, assignment.client_id)
            else:
                # TEAM_SCOPED: explicit team members, from two sources -
                # portal-curated ManagerEmployeeAssignment rows (admin
                # picked them by hand) UNION the BambooHR-sourced Client
                # Manager relationship for this exact client, matched by
                # the caller's own verified normalized login email (see
                # _bamboo_client_manager_employee_ids). This is NOT an
                # auto-grant of the Client Manager relationship itself -
                # a UserClientAssignment for this client must already
                # exist and be admin-approved to reach this branch at
                # all (see docs/ROLE_RELATIONSHIP_ARCHITECTURE.md and
                # docs/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md §6, which
                # this narrows rather than overrides: BambooHR data is
                # still never sufficient on its own to create a
                # relationship, only to compute *which employees, at a
                # client the caller is already approved to manage,* they
                # can see). A manager with zero rows from either source
                # correctly ends up with zero employees — never falls
                # back to the whole client (FLOW.md §13 case 7).
                scope.visible_client_ids.add(assignment.client_id)
                scope.visible_employee_ids |= _team_scoped_employee_ids(db, assignment.id)
                scope.visible_employee_ids |= _bamboo_client_manager_employee_ids(
                    db, email_normalized=user.email_normalized, client_id=assignment.client_id
                )

    scope.visible_employee_ids |= _bp_employee_ids(db, user.id)

    return scope


def _internal_bench_client_ids(db: Session) -> set[uuid.UUID]:
    # needs_review is included here too (defense in depth): an
    # unreconciled legacy row is an ambiguous internal pseudo-client, not
    # a genuine external client - CLIENT_USER/CLIENT_MANAGER must never
    # see it either, exactly like a confirmed Internal Bench row.
    rows = db.query(Client.id).filter(Client.classification.in_(("internal_bench", "needs_review"))).all()
    return {row[0] for row in rows}


def _current_employee_ids_for_client(db: Session, client_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        db.query(EmployeeClientAssignment.employee_id)
        .filter(EmployeeClientAssignment.client_id == client_id, EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    return {row[0] for row in rows}


def _team_scoped_employee_ids(db: Session, user_client_assignment_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        db.query(ManagerEmployeeAssignment.employee_id)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == user_client_assignment_id,
            ManagerEmployeeAssignment.status == STATUS_ACTIVE,
        )
        .all()
    )
    return {row[0] for row in rows}


def _bamboo_client_manager_employee_ids(
    db: Session, *, email_normalized: str, client_id: uuid.UUID
) -> set[uuid.UUID]:
    """
    Employee ids reachable via the normalized-email-matched BambooHR
    Client Manager relationship (app/models/client_manager.py), scoped
    strictly to this one client_id and to currently-linked assignments
    only. Never crosses into another client's roster and never touches
    Diji BP (app/models/assignment.py's EmployeeBPAssignment is a wholly
    separate table with its own separate resolution — see
    _bp_employee_ids) — a Client Manager relationship can never grant BP
    visibility and vice versa, per the explicit requirement.
    """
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
            ClientManager.is_active.is_(True),
            EmployeeClientAssignmentManager.is_current.is_(True),
            EmployeeClientAssignment.status == "CURRENT",
        )
        .all()
    )
    return {row[0] for row in rows}


def _bp_employee_ids(db: Session, user_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        db.query(EmployeeBPAssignment.employee_id)
        .filter(EmployeeBPAssignment.user_id == user_id, EmployeeBPAssignment.status == STATUS_ACTIVE)
        .all()
    )
    return {row[0] for row in rows}
