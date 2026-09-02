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

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    STATUS_ACTIVE,
    ManagerEmployeeAssignment,
    UserClientAssignment,
)
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.derived_access import (
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    DerivedAccessGrant,
)
from app.models.employee import EmployeeClientAssignment
from app.models.user import User
from app.services.derived_access_config import resolve_effective_config

# ClientRelationship.source values: a portal/admin grant vs an
# automatically derived BambooHR-relationship grant.
RELATIONSHIP_SOURCE_PORTAL = "PORTAL"
RELATIONSHIP_SOURCE_DERIVED = "DERIVED_BAMBOOHR"


@dataclass
class ClientRelationship:
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None
    source: str = RELATIONSHIP_SOURCE_PORTAL


@dataclass
class Scope:
    user_id: uuid.UUID
    is_portal_admin: bool
    client_relationships: list[ClientRelationship] = field(default_factory=list)
    visible_client_ids: set[uuid.UUID] = field(default_factory=set)
    visible_employee_ids: set[uuid.UUID] = field(default_factory=set)
    # True when at least one ACTIVE derived Business Partner grant
    # contributed employee visibility. Drives the "Business Partner" label
    # in /api/v1/me - the BP branch never adds a client, so a pure BP
    # otherwise looks identical to "no relationship".
    derived_business_partner: bool = False
    # Employee ids visible ONLY through a derived BUSINESS_PARTNER grant -
    # i.e. via app/services/derived_access.py, never via a client-scoped
    # relationship. A BP has zero entries in visible_client_ids by design
    # (see _apply_derived_grants below), so the usual "is this employee's
    # client one of my visible clients" gate used elsewhere to stop
    # cross-client leakage via a shared employee (docs: "a Client A-only
    # user must never learn Anna's Client B relationship") would otherwise
    # also hide a BP's OWN employees' client context - there is no
    # meaningful "visible client" concept for a BP to gate against.
    # Consumers (repositories/employees.py's client-relationship lookups,
    # repositories/leave_reads.py's leave queries) treat membership in
    # this set as authorization to show that employee's own current
    # client/leave data without an additional visible_client_ids check -
    # this never grants anything beyond what the employee-level grant
    # already authorizes (no other employee, no client-wide access).
    bp_derived_employee_ids: set[uuid.UUID] = field(default_factory=set)

    def can_see_client(self, client_id: uuid.UUID) -> bool:
        return self.is_portal_admin or client_id in self.visible_client_ids

    def can_see_employee(self, employee_id: uuid.UUID) -> bool:
        return self.is_portal_admin or employee_id in self.visible_employee_ids


def compute_scope(db: Session, user: User, *, settings: Settings | None = None) -> Scope:
    settings = settings or get_settings()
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

    _apply_derived_grants(db, scope, user, bench_client_ids, settings)

    return scope


def _apply_derived_grants(
    db: Session, scope: Scope, user: User, bench_client_ids: set[uuid.UUID], settings: Settings
) -> None:
    """
    Additively folds in ACTIVE materialized derived grants
    (app/services/derived_access.py).

    Gated: does nothing unless the effective config (database-backed
    operational config if present, else the deployment-default
    DERIVED_ACCESS_READ_ENABLED setting - see
    app/services/derived_access_config.py) says read is enabled. Also
    does nothing while the user is identity-quarantined
    (derived_access_quarantined_at set) - direct admin/pre-assignment
    grants are unaffected either way.

    When applied:

    - CLIENT_MANAGER  -> TEAM_SCOPED only. Adds the client + exactly the
      employees currently linked to this person through the BambooHR
      client-manager junctions (_bamboo_client_manager_employee_ids -
      resolved live, so junction churn is reflected immediately). Never
      client-wide; never a whole-client fallback.
    - BUSINESS_PARTNER -> employee ids ONLY. Never adds the employee's
      client, never their co-workers, never a hidden second-client
      relationship. A pure BP therefore contributes nothing to
      visible_client_ids.

    A derived relationship to an internal-bench / needs-review client is
    dropped (defense in depth - reconciliation already excludes these).
    """
    if not resolve_effective_config(db, settings).read_enabled:
        return
    if user.derived_access_quarantined_at is not None:
        # Identity is not currently trustworthy - never serve derived
        # scope until a clean reconciliation clears the quarantine.
        return

    grants = (
        db.query(DerivedAccessGrant)
        .filter(
            DerivedAccessGrant.user_id == user.id,
            DerivedAccessGrant.status == GRANT_ACTIVE,
        )
        .all()
    )
    for grant in grants:
        if grant.kind == KIND_CLIENT_MANAGER and grant.client_id is not None:
            if grant.client_id in bench_client_ids:
                continue
            scope.client_relationships.append(
                ClientRelationship(
                    client_id=grant.client_id,
                    assignment_type=CLIENT_MANAGER,
                    manager_scope=grant.manager_scope or "TEAM_SCOPED",
                    source=RELATIONSHIP_SOURCE_DERIVED,
                )
            )
            scope.visible_client_ids.add(grant.client_id)
            scope.visible_employee_ids |= _bamboo_client_manager_employee_ids(
                db, email_normalized=user.email_normalized, client_id=grant.client_id
            )
        elif grant.kind == KIND_BUSINESS_PARTNER and grant.employee_id is not None:
            scope.visible_employee_ids.add(grant.employee_id)
            scope.bp_derived_employee_ids.add(grant.employee_id)
            scope.derived_business_partner = True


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
    only. Never crosses into another client's roster.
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
            ClientManager.is_active == true(),
            EmployeeClientAssignmentManager.is_current == true(),
            EmployeeClientAssignment.status == "CURRENT",
        )
        .all()
    )
    return {row[0] for row in rows}
