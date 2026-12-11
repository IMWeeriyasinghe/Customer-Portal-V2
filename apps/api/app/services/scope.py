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
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.rbac import ROLE_ORG_WIDE_VIEWER, ROLES_IMPLYING_UNRESTRICTED
from app.models.team_member_override import EXCLUSION_STATUS_ACTIVE, TeamMemberExclusion
from app.models.user import User
from app.repositories.rbac import active_role_keys_for_user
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
    # True for a holder of the portal_administrator role (or the
    # is_portal_admin shim) - sees every client including internal-bench /
    # needs-review. A strict superset of all_clients_read below.
    unrestricted: bool = False
    # True for a holder of the org_wide_viewer role (or unrestricted) -
    # reads every EXTERNAL client, never internal-bench / needs-review.
    # Informational/policy flag; the actual row breadth for org_wide_viewer
    # is realized by populating visible_client_ids/visible_employee_ids
    # below, so every existing scope.can_see_*() / visible_*_ids consumer
    # works unchanged with no additional "is this all_clients_read" branch.
    all_clients_read: bool = False
    # False only for org_wide_viewer: manager-equivalent read minus
    # date_of_birth (architecture plan §6). True for every relationship-
    # derived persona (Client User/Manager/Diji CS/Business Partner) and
    # for portal_administrator.
    hr_detail_visible: bool = True
    # v2.28.0 (CP-02): employees this caller must never see - Back of House
    # (BambooHR Department "Dijital Team") and never-synced (NULL department,
    # fail-closed) employees - computed from the EFFECTIVE user's permissions
    # by app/services/employee_eligibility.hidden_employee_ids_for. Empty
    # when BACK_OF_HOUSE_EXCLUSION_ENABLED is off or the caller holds
    # employees.back_of_house.view (Portal Super Administrator). Already
    # subtracted from visible_employee_ids; every UNRESTRICTED / admin
    # "all employees" query path must also filter by it.
    excluded_employee_ids: set[uuid.UUID] = field(default_factory=set)

    @property
    def full_admin(self) -> bool:
        """(v2.29.0) Administrator-wide data access by EITHER signal - the
        legacy users.is_portal_admin column or an active Portal Administrator /
        Portal Super Administrator role (compute_scope sets `unrestricted`
        only on those two paths). Use this, not the raw column mirror, for
        "admin sees everything" branches so a role-only (Super) Administrator
        is never treated as less than an administrator."""
        return self.is_portal_admin or self.unrestricted

    def can_see_client(self, client_id: uuid.UUID) -> bool:
        return self.is_portal_admin or self.unrestricted or client_id in self.visible_client_ids

    def can_see_employee(self, employee_id: uuid.UUID) -> bool:
        if employee_id in self.excluded_employee_ids:
            return False
        return self.is_portal_admin or self.unrestricted or employee_id in self.visible_employee_ids


def compute_scope(db: Session, user: User, *, settings: Settings | None = None) -> Scope:
    settings = settings or get_settings()
    scope = Scope(user_id=user.id, is_portal_admin=user.is_portal_admin)
    scope.excluded_employee_ids = _back_of_house_hidden_ids(db, user, settings)

    if user.is_portal_admin:
        # Global access; still explicitly computed (not "everything by
        # default") so admin-only behaviour stays a deliberate, auditable
        # code path rather than an absence of a check.
        scope.unrestricted = True
        scope.all_clients_read = True
        return scope

    active_role_keys = active_role_keys_for_user(db, user.id)

    # v2.28.0: Portal Super Administrator is a superset of Administrator.
    if active_role_keys & set(ROLES_IMPLYING_UNRESTRICTED):
        # A user holding the role without (yet) the legacy boolean - e.g.
        # granted purely through the new role-management flow. Same
        # unbounded access as the is_portal_admin branch above;
        # scope.is_portal_admin itself is left as the raw column mirror
        # (False here) so /me.is_portal_admin never reports something the
        # users row doesn't actually contain - scope.unrestricted is the
        # authoritative "full access" signal for data-visibility purposes.
        scope.unrestricted = True
        scope.all_clients_read = True
        return scope

    active_assignments = (
        db.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == user.id, UserClientAssignment.status == STATUS_ACTIVE)
        .all()
    )

    bench_client_ids = _internal_bench_client_ids(db)

    # Raw (pre-exclusion) employee ids for each TEAM_SCOPED Client Manager
    # relationship this user holds, keyed by client_id (unique per user,
    # since a user has at most one active UserClientAssignment per client).
    # Deliberately NOT unioned into scope.visible_employee_ids yet, and
    # deliberately NOT exclusion-filtered yet: a _apply_derived_grants
    # CLIENT_MANAGER grant for this same client (see below - a BambooHR-
    # reconciliation-materialized grant can coexist with a portal
    # UserClientAssignment for the identical manager+client pairing) must
    # get a chance to contribute its own BambooHR-derived ids into this
    # SAME set first, so that the exclusion subtraction - applied exactly
    # once, after every source for this client has contributed - can
    # never be bypassed by a second union arriving after it ran. This is
    # the fix for the Hide-reversal bug: previously the exclusion was
    # subtracted here, mid-loop, and _apply_derived_grants's later
    # unconditional union of the same BambooHR ids for a dual-coverage
    # manager silently undid it.
    team_manager_pending: dict[uuid.UUID, tuple[uuid.UUID, set[uuid.UUID]]] = {}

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
                # all (see docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md and
                # docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md §6, which
                # this narrows rather than overrides: BambooHR data is
                # still never sufficient on its own to create a
                # relationship, only to compute *which employees, at a
                # client the caller is already approved to manage,* they
                # can see). A manager with zero rows from either source
                # correctly ends up with zero employees — never falls
                # back to the whole client (FLOW.md §13 case 7).
                scope.visible_client_ids.add(assignment.client_id)
                # Raw (pre-exclusion) union via the shared TEAM_SCOPED
                # resolver (see resolve_team_scoped_employee_ids below) -
                # exclusion is intentionally NOT applied here
                # (user_client_assignment_id=None): the deferred,
                # single-pass exclusion subtraction after
                # _apply_derived_grants (below) is what fixes the
                # Hide-reversal/dual-coverage bug described above; this
                # same shared assembly step is also used, WITH immediate
                # exclusion, by derived_access.py::compute_prospective_scope.
                team_employee_ids = resolve_team_scoped_employee_ids(
                    db,
                    client_id=assignment.client_id,
                    email_normalized=user.email_normalized,
                    portal_selected_employee_ids=_team_scoped_employee_ids(db, assignment.id),
                    user_client_assignment_id=None,
                )
                # BambooHR Team Defaults with Portal Add/Hide Overrides
                # (v2.7.0): a portal-hidden employee must be subtracted
                # LAST, after EVERY source for this exact manager+client
                # relationship has contributed - including a matching
                # _apply_derived_grants CLIENT_MANAGER grant for the same
                # client, which runs after this loop. So the exclusion
                # subtraction itself is deferred to the single finalization
                # pass below the _apply_derived_grants call, strictly for
                # THIS manager's own user_client_assignment_id, never
                # affecting any other manager who may independently see
                # the same employee.
                team_manager_pending[assignment.client_id] = (assignment.id, team_employee_ids)

    if ROLE_ORG_WIDE_VIEWER in active_role_keys:
        # Manager-equivalent read across every EXTERNAL client (architecture
        # plan §4/§6) - bench_client_ids is already excluded, matching the
        # CLIENT_USER/CLIENT_MANAGER internal-bench exclusion above. Adds to
        # (never replaces) whatever relationship-derived breadth the loop
        # above already computed, so a user who is BOTH org_wide_viewer and,
        # say, a Client Manager somewhere loses nothing.
        #
        # hr_detail_visible is left at its default True (2026-09 correction,
        # user-directed): an Organisation-wide Viewer sees date_of_birth in
        # Assigned Team for employees WITHIN their authorised scope, exactly
        # as a Client Manager does - never for an out-of-scope employee
        # (date_of_birth only ever rides scope-filtered rows). This reverses
        # the earlier "redact DOB for org_wide_viewer" decision.
        scope.all_clients_read = True
        external_client_ids = _all_external_client_ids(db, bench_client_ids)
        scope.visible_client_ids |= external_client_ids
        for client_id in external_client_ids:
            scope.visible_employee_ids |= _current_employee_ids_for_client(db, client_id)

    _apply_derived_grants(db, scope, user, bench_client_ids, settings, team_manager_pending)

    # Single, final exclusion pass for every TEAM_SCOPED Client Manager
    # relationship this user holds, now that both possible sources - the
    # main-loop portal UserClientAssignment union above AND any matching
    # _apply_derived_grants CLIENT_MANAGER grant for the same client -
    # have had their chance to contribute. This is what makes Hide
    # authoritative regardless of how many independent sources would
    # otherwise re-introduce the same employee (the proven dual-coverage
    # failure mode: a portal relationship AND a reconciliation-derived
    # grant for the identical manager+client).
    for assignment_id, employee_ids in team_manager_pending.values():
        employee_ids -= _hidden_team_member_employee_ids(db, assignment_id)
        scope.visible_employee_ids |= employee_ids

    # v2.28.0 (CP-02): Back of House exclusion - applied LAST, after every
    # relationship/derived source has contributed, so no source can
    # re-introduce a hidden employee.
    scope.visible_employee_ids -= scope.excluded_employee_ids
    scope.bp_derived_employee_ids -= scope.excluded_employee_ids
    return scope


def _back_of_house_hidden_ids(db: Session, user: User, settings: Settings) -> set[uuid.UUID]:
    # Deferred import: permissions imports models only, but keep scope's
    # import graph unchanged for callers that import it early.
    from app.services.employee_eligibility import exclusion_active, hidden_employee_ids_for
    from app.services.permissions import compute_permissions

    if not exclusion_active(settings):
        return set()
    return hidden_employee_ids_for(db, compute_permissions(db, user, settings=settings).permissions, settings)


def _apply_derived_grants(
    db: Session,
    scope: Scope,
    user: User,
    bench_client_ids: set[uuid.UUID],
    settings: Settings,
    team_manager_pending: dict[uuid.UUID, tuple[uuid.UUID, set[uuid.UUID]]],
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

      If this user also holds an active portal UserClientAssignment for
      the SAME client (team_manager_pending already has an entry for
      grant.client_id - populated by compute_scope's main loop above),
      this is "dual coverage": the same manager+client relationship is
      independently tracked both by a portal relationship row and by a
      reconciliation-derived grant. The derived ids are folded into that
      SAME pending set rather than unioned straight into
      scope.visible_employee_ids, so the single exclusion pass compute_scope
      runs after this function returns subtracts an active Hide from
      BOTH sources at once - a Hide can never be silently reversed by
      whichever source runs second. A grant with no matching portal
      assignment (no team_manager_pending entry) has no
      user_client_assignment_id to key an exclusion to, so it is unioned
      directly - there is nothing to hide from the moment the portal
      relationship itself doesn't exist.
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
            derived_employee_ids = _bamboo_client_manager_employee_ids(
                db, email_normalized=user.email_normalized, client_id=grant.client_id
            )
            if grant.client_id in team_manager_pending:
                # Dual coverage: fold into the SAME pending set the main
                # loop built for this client's portal UserClientAssignment,
                # so the deferred exclusion pass in compute_scope applies
                # to the union of both sources, not just the first.
                team_manager_pending[grant.client_id][1].update(derived_employee_ids)
            else:
                scope.visible_employee_ids |= derived_employee_ids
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


def internal_bench_client_ids(db: Session) -> set[uuid.UUID]:
    """Public wrapper - used outside this module by the View-As containment check
    (app/services/impersonation.py)."""
    return _internal_bench_client_ids(db)


def _all_external_client_ids(db: Session, bench_client_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Every active client id that is not internal-bench / needs-review."""
    rows = db.query(Client.id).filter(Client.is_active == true()).all()
    return {row[0] for row in rows if row[0] not in bench_client_ids}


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


def _hidden_team_member_employee_ids(db: Session, user_client_assignment_id: uuid.UUID) -> set[uuid.UUID]:
    """
    Employee ids this ONE Team-scoped Client Manager relationship has
    portal-hidden (app/models/team_member_override.py). Never affects any
    other manager/client relationship, and never touches BambooHR.
    """
    rows = (
        db.query(TeamMemberExclusion.employee_id)
        .filter(
            TeamMemberExclusion.user_client_assignment_id == user_client_assignment_id,
            TeamMemberExclusion.status == EXCLUSION_STATUS_ACTIVE,
        )
        .all()
    )
    return {row[0] for row in rows}


def resolve_team_scoped_employee_ids(
    db: Session,
    *,
    client_id: uuid.UUID,
    email_normalized: str,
    portal_selected_employee_ids: set[uuid.UUID],
    user_client_assignment_id: uuid.UUID | None,
) -> set[uuid.UUID]:
    """
    THE single shared TEAM_SCOPED Client Manager employee-visibility rule
    (v2.9.0 parity fix):

        portal_selected_employee_ids (portal-curated team members, already
        validated by the caller - see team_member_employee_ids_valid_for_client)
        UNION bamboo-derived employees for this exact manager+client
        MINUS active exclusions for user_client_assignment_id, when one is
        supplied.

    Callers:
    - compute_scope's real, provisioned TEAM_SCOPED path (above) - calls
      this WITHOUT an exclusion id (user_client_assignment_id=None) and
      defers the actual exclusion subtraction to its own single
      finalization pass, because a matching _apply_derived_grants
      CLIENT_MANAGER grant for the same client must get a chance to
      contribute first (the Hide-reversal / dual-coverage fix - see the
      comments above compute_scope). Exclusion is applied once, after this
      function's result has been merged with any derived-grant ids.
    - app/services/derived_access.py::compute_prospective_scope's
      TEAM_SCOPED preview - a never-logged-in identity holds no
      UserClientAssignment yet, so there is no dual-coverage case and no
      exclusion row could possibly exist for it; it therefore also passes
      user_client_assignment_id=None, and the omission is correct by
      construction rather than a gap. The exclusion-id parameter is still
      exercised directly by this module's own unit tests, to prove the
      subtraction mechanism itself matches the real path's.

    A manager with zero ids from either source correctly yields the empty
    set - never a whole-client fallback (FLOW.md §13 case 7).
    """
    employee_ids = set(portal_selected_employee_ids)
    employee_ids |= _bamboo_client_manager_employee_ids(
        db, email_normalized=email_normalized, client_id=client_id
    )
    if user_client_assignment_id is not None:
        employee_ids -= _hidden_team_member_employee_ids(db, user_client_assignment_id)
    return employee_ids


def team_member_employee_ids_valid_for_client(
    db: Session, employee_ids: set[uuid.UUID], client_id: uuid.UUID
) -> set[uuid.UUID]:
    """
    Of `employee_ids` (portal-curated TEAM_SCOPED selections, from either
    ManagerEmployeeAssignment post-conversion or
    PortalPreassignmentEmployeeAssignment pre-conversion), the subset that
    are CURRENTLY a real, active employee of `client_id`. Shared by
    provisioning.py's conversion-time re-validation
    (_team_scope_conversion_blocked_reason) and
    derived_access.py::compute_prospective_scope's preview, so both reject
    a stale/moved/deactivated selection identically - the roster can
    change between pre-assignment time and either first login or a
    pre-login preview.
    """
    if not employee_ids:
        return set()
    rows = (
        db.query(Employee.id)
        .join(EmployeeClientAssignment, EmployeeClientAssignment.employee_id == Employee.id)
        .filter(
            Employee.id.in_(employee_ids),
            Employee.status == "Active",
            EmployeeClientAssignment.client_id == client_id,
            EmployeeClientAssignment.status == "CURRENT",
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
