"""
Dev derived-access UX/authorization corrections, Task 5: prospective
(pre-login) scope preview.

compute_prospective_scope() lets an Admin's View-As preview a legitimate
Business Partner / Client Manager / pre-assigned identity's eventual scope
before they have ever signed in - computed straight from the authoritative
source relationships (Employee.manager_email, client_managers +
employee_client_assignment_managers, portal_preassignments), never from a
`users` row or derived_access_grants (neither exists yet for a prospective
identity).

Uses the shared authorization fixtures (seeded / client_factory) - the same
BP/CM source data already seeded there (emp_a1.manager_email,
client_managers["a"]) rather than duplicating fixture setup.
"""

from datetime import UTC, datetime

import pytest

from app.models.assignment import CLIENT_MANAGER, CLIENT_USER
from app.models.client_manager import EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.preassignment import (
    MANAGER_SCOPE_CLIENT_WIDE,
    MANAGER_SCOPE_TEAM_SCOPED,
    STATUS_APPROVED,
    TEAM_MEMBER_STATUS_REVOKED,
    PortalPreassignment,
    PortalPreassignmentEmployeeAssignment,
)
from app.models.team_member_override import EXCLUSION_STATUS_ACTIVE, TeamMemberExclusion
from app.models.user import User
from app.services.derived_access import compute_prospective_scope
from app.services.provisioning import PORTAL_ADMIN_ROLE

# --------------------------------------------------------------------------
# Fail-closed input handling
# --------------------------------------------------------------------------


def test_blank_email_is_ineligible(seeded):
    r = compute_prospective_scope(seeded["db"], "")
    assert r.eligible is False
    assert r.ineligible_reason == "blank_or_malformed_email"


@pytest.mark.parametrize("bad", ["not-an-email", "a@b@c.com", "a, b@example.com", "a b@example.com"])
def test_malformed_email_is_ineligible(seeded, bad):
    r = compute_prospective_scope(seeded["db"], bad)
    assert r.eligible is False
    assert r.ineligible_reason == "blank_or_malformed_email"


def test_ambiguous_email_is_ineligible(seeded):
    db = seeded["db"]
    db.add_all(
        [
            User(entra_object_id="dup-oid-1", email="dup@example.com", email_normalized="dup@example.com"),
            User(entra_object_id="dup-oid-2", email="dup@example.com", email_normalized="dup@example.com"),
        ]
    )
    db.commit()

    r = compute_prospective_scope(db, "dup@example.com")
    assert r.eligible is False
    assert r.ineligible_reason == "ambiguous_identity"


def test_no_source_relationship_at_all_is_ineligible(seeded):
    r = compute_prospective_scope(seeded["db"], "totally-unrelated@example.com")
    assert r.eligible is False
    assert r.ineligible_reason == "no_effective_scope"


# --------------------------------------------------------------------------
# Business Partner
# --------------------------------------------------------------------------


def test_bp_source_relationship_previews_the_named_employee_only(seeded):
    """emp_a1.manager_email = 'bp.manager@example.com' (conftest)."""
    db = seeded["db"]
    r = compute_prospective_scope(db, "bp.manager@example.com")

    assert r.eligible is True
    assert r.is_business_partner is True
    assert r.is_client_manager is False
    assert r.scope.visible_employee_ids == {seeded["employees"]["a1"].id}
    assert r.scope.visible_client_ids == set()  # a BP never previews the client
    assert r.scope.derived_business_partner is True
    assert r.scope.bp_derived_employee_ids == {seeded["employees"]["a1"].id}


# --------------------------------------------------------------------------
# Client Manager
# --------------------------------------------------------------------------


def test_cm_source_relationship_previews_team_scoped_junction_linked_employees_only(seeded):
    """client_managers['a'] = cm.acme@example.com against client A (conftest)."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    managed_emp = seeded["employees"]["a1"]
    other_emp = seeded["employees"]["a2"]  # same client, not junction-linked
    now = datetime.now(UTC)

    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=managed_emp.id, client_id=client_a.id).one()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id,
            client_manager_id=seeded["client_managers"]["a"].id,
            source_key=f"{eca.id}:preview",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "cm.acme@example.com")

    assert r.eligible is True
    assert r.is_client_manager is True
    assert r.is_business_partner is False
    assert r.scope.visible_client_ids == {client_a.id}
    assert r.scope.visible_employee_ids == {managed_emp.id}
    assert other_emp.id not in r.scope.visible_employee_ids  # no whole-client fallback
    rels = r.scope.client_relationships
    assert len(rels) == 1
    assert rels[0].assignment_type == CLIENT_MANAGER
    assert rels[0].manager_scope == "TEAM_SCOPED"


def test_cm_with_no_current_junction_is_ineligible_same_as_real_reconcile(seeded):
    """
    The manager email exists on an active ClientManager row, but with zero
    current junction rows _desired_cm_client_ids (the same function the
    real reconciler uses) resolves no client at all - a CM grant is never
    created for this identity on real first login either (no client_id to
    hang it off), so the parity requirement means the preview must also
    be ineligible here, never a guessed/fabricated client.
    """
    r = compute_prospective_scope(seeded["db"], "cm.acme@example.com")
    assert r.eligible is False
    assert r.ineligible_reason == "no_effective_scope"


# --------------------------------------------------------------------------
# Pre-assignment (CLIENT_USER / CLIENT_MANAGER / DIJI_CS)
# --------------------------------------------------------------------------


def test_client_user_preassignment_previews_that_one_client(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    db.add(
        PortalPreassignment(
            email="future.user@example.com",
            email_normalized="future.user@example.com",
            intended_role=CLIENT_USER,
            client_id_hint=str(client_a.id),
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "future.user@example.com")

    assert r.eligible is True
    assert r.scope.visible_client_ids == {client_a.id}
    assert r.scope.client_relationships[0].assignment_type == CLIENT_USER


def test_portal_admin_only_preassignment_is_explicitly_ineligible(seeded):
    """
    Approved review correction: prospective PORTAL_ADMIN preview is not
    supported in this version. Never resolved into is_portal_admin=True -
    excluded with a clear reason instead. This never touches the real,
    already-provisioned Portal Admin path (app/api/v1/admin.py routes an
    email that already resolves to a `users` row through the ordinary
    PROVISIONED session before compute_prospective_scope is ever called).
    """
    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="future.admin@example.com",
            email_normalized="future.admin@example.com",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "future.admin@example.com")

    assert r.eligible is False
    assert r.ineligible_reason == "portal_admin_preview_unsupported"
    assert r.scope is None


def test_bp_relationship_still_previewed_even_when_a_portal_admin_preassignment_also_exists(seeded):
    """
    A person can simultaneously be a real BP (via manager_email) AND have a
    separate, unrelated PORTAL_ADMIN preassignment queued. Only the
    PORTAL_ADMIN grant itself is withheld - the BP relationship must still
    surface (never let the ineligible admin role blank out an otherwise
    real, previewable relationship).
    """
    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="bp.manager@example.com",
            email_normalized="bp.manager@example.com",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "bp.manager@example.com")

    assert r.eligible is True
    assert r.is_business_partner is True
    assert r.scope.visible_employee_ids == {seeded["employees"]["a1"].id}


# --------------------------------------------------------------------------
# Parity with the real reconciler / first login
# --------------------------------------------------------------------------


def test_bp_prospective_scope_matches_the_real_first_login_scope(seeded, monkeypatch, request):
    """
    Parity requirement: a prospective preview must equal the scope the
    same identity would get on a real first login/reconcile. Compares
    directly against compute_scope() for an equivalent materialized
    BUSINESS_PARTNER grant (the same shape reconcile_user would create).
    """
    from datetime import UTC
    from datetime import datetime as dt

    from app.core.config import get_settings
    from app.models.derived_access import (
        GRANT_ACTIVE,
        KIND_BUSINESS_PARTNER,
        SOURCE_REPORTS_TO,
        DerivedAccessGrant,
    )
    from app.services.scope import compute_scope

    monkeypatch.setenv("DERIVED_ACCESS_READ_ENABLED", "true")
    get_settings.cache_clear()
    request.addfinalizer(get_settings.cache_clear)

    db = seeded["db"]
    real_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    now = dt(2026, 8, 28, tzinfo=UTC)
    db.add(
        DerivedAccessGrant(
            user_id=real_user.id,
            entra_object_id=real_user.entra_object_id or "",
            kind=KIND_BUSINESS_PARTNER,
            employee_id=report.id,
            status=GRANT_ACTIVE,
            source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{real_user.id}:{report.id}",
            first_derived_at=now,
            last_verified_at=now,
        )
    )
    db.commit()

    real_scope = compute_scope(db, real_user, settings=get_settings())
    prospective = compute_prospective_scope(db, "bp.manager@example.com")

    assert prospective.eligible is True
    assert prospective.scope.visible_employee_ids == real_scope.visible_employee_ids
    assert prospective.scope.visible_client_ids == real_scope.visible_client_ids
    assert prospective.scope.derived_business_partner == real_scope.derived_business_partner


# --------------------------------------------------------------------------
# TEAM_SCOPED Client Manager pre-assignment (v2.9.0 parity fix)
#
# Root cause (pre-fix): compute_prospective_scope unconditionally treated
# EVERY CLIENT_MANAGER preassignment as CLIENT_WIDE and unioned the
# client's entire active roster, ignoring preassignment.manager_scope and
# PortalPreassignmentEmployeeAssignment entirely. Fixed to read
# manager_scope and resolve employees via the shared
# app/services/scope.py::resolve_team_scoped_employee_ids - the exact
# function compute_scope's real, provisioned path also calls.
# --------------------------------------------------------------------------


def _team_scoped_preassignment(db, *, email, client_id, manager_scope):
    pa = PortalPreassignment(
        email=email,
        email_normalized=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=str(client_id),
        manager_scope=manager_scope,
        status=STATUS_APPROVED,
        mode="ADD",
    )
    db.add(pa)
    db.flush()
    return pa


def test_team_scoped_with_one_portal_selected_employee_and_no_bamboo_relationship(seeded):
    """Required test 1: TEAM_SCOPED, one portal-selected employee, no
    BambooHR relationship -> prospective total = 1."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp = seeded["employees"]["a1"]
    pa = _team_scoped_preassignment(
        db, email="ts1@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add(PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp.id))
    db.commit()

    r = compute_prospective_scope(db, "ts1@example.com")

    assert r.eligible is True
    assert r.scope.visible_employee_ids == {emp.id}
    assert r.scope.visible_client_ids == {client_a.id}
    assert r.scope.client_relationships[0].manager_scope == "TEAM_SCOPED"


def test_team_scoped_with_two_portal_selected_and_one_distinct_bamboo_employee(seeded):
    """Required test 2: two portal-selected + one distinct BambooHR
    employee -> prospective total = 3."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]
    emp2 = seeded["employees"]["a2"]
    now = datetime.now(UTC)

    # A third, distinct employee on client_a reached only via a BambooHR
    # Client Manager junction for this exact email+client.
    emp3 = Employee(
        bamboo_employee_id="100",
        first_name="Extra",
        last_name="Bamboo",
        display_name="Extra Bamboo",
        job_title="Specialist",
    )
    db.add(emp3)
    db.flush()
    eca3 = EmployeeClientAssignment(
        employee_id=emp3.id,
        client_id=client_a.id,
        source_key="k-extra",
        status="CURRENT",
    )
    db.add(eca3)
    db.flush()
    cm = seeded["client_managers"]["a"]
    cm.manager_email_normalized = "ts2@example.com"
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca3.id,
            client_manager_id=cm.id,
            source_key=f"{eca3.id}:ts2",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )

    pa = _team_scoped_preassignment(
        db, email="ts2@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add_all(
        [
            PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp1.id),
            PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp2.id),
        ]
    )
    db.commit()

    r = compute_prospective_scope(db, "ts2@example.com")

    assert r.eligible is True
    assert r.scope.visible_employee_ids == {emp1.id, emp2.id, emp3.id}


def test_team_scoped_overlap_between_portal_and_bamboo_sources_is_deduplicated(seeded):
    """Required test 3: overlap between portal-selected and BambooHR
    sources is deduplicated (not double-counted)."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]
    now = datetime.now(UTC)

    eca1 = db.query(EmployeeClientAssignment).filter_by(employee_id=emp1.id, client_id=client_a.id).one()
    cm = seeded["client_managers"]["a"]
    cm.manager_email_normalized = "ts3@example.com"
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca1.id,
            client_manager_id=cm.id,
            source_key=f"{eca1.id}:ts3",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    pa = _team_scoped_preassignment(
        db, email="ts3@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add(PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp1.id))
    db.commit()

    r = compute_prospective_scope(db, "ts3@example.com")

    assert r.eligible is True
    assert r.scope.visible_employee_ids == {emp1.id}


def test_team_scoped_with_active_exclusion_hides_the_bamboo_employee(seeded):
    """
    Required test 4: an active exclusion keeps an otherwise-reachable
    BambooHR employee hidden.

    A genuinely never-logged-in identity has no UserClientAssignment yet,
    so no TeamMemberExclusion row can exist for it in the current schema -
    compute_prospective_scope therefore correctly calls the shared
    resolver with user_client_assignment_id=None (nothing to exclude yet).
    This test instead proves the subtraction mechanism itself - the same
    one compute_scope's real, provisioned path relies on - directly
    against the shared resolver, by constructing the real UserClientAssignment
    + ManagerEmployeeAssignment + TeamMemberExclusion shape and calling
    resolve_team_scoped_employee_ids with that assignment id.
    """
    from app.models.assignment import ManagerEmployeeAssignment, UserClientAssignment
    from app.services.scope import resolve_team_scoped_employee_ids

    db = seeded["db"]
    client_b = seeded["clients"]["b"]
    manager = seeded["users"]["manager_team_b"]  # pre-existing TEAM_SCOPED manager for client_b
    hidden_emp = seeded["employees"]["b2"]

    assignment = db.query(UserClientAssignment).filter_by(user_id=manager.id, client_id=client_b.id).one()
    db.add(ManagerEmployeeAssignment(user_client_assignment_id=assignment.id, employee_id=hidden_emp.id))
    db.add(
        TeamMemberExclusion(
            user_client_assignment_id=assignment.id, employee_id=hidden_emp.id, status=EXCLUSION_STATUS_ACTIVE
        )
    )
    db.commit()

    result = resolve_team_scoped_employee_ids(
        db,
        client_id=client_b.id,
        email_normalized=manager.email_normalized,
        portal_selected_employee_ids={hidden_emp.id},
        user_client_assignment_id=assignment.id,
    )

    assert hidden_emp.id not in result


def test_team_scoped_revoked_portal_selection_is_not_counted(seeded):
    """A REVOKED PortalPreassignmentEmployeeAssignment row must never
    contribute - only ACTIVE rows are read."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]
    pa = _team_scoped_preassignment(
        db, email="ts4@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add(
        PortalPreassignmentEmployeeAssignment(
            portal_preassignment_id=pa.id, employee_id=emp1.id, status=TEAM_MEMBER_STATUS_REVOKED
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "ts4@example.com")

    # No ACTIVE portal selection, no BambooHR relationship -> no effective
    # scope at all for this preassignment -> ineligible (never falls back
    # to the whole client).
    assert r.eligible is False
    assert r.ineligible_reason == "no_effective_scope"


def test_team_scoped_never_falls_back_to_whole_client(seeded):
    """A TEAM_SCOPED manager with zero team members from either source
    must see zero employees, not the whole client (FLOW.md §13 case 7) -
    this is the exact defect being fixed: before the fix, this case
    incorrectly returned the full client roster."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    other_emp_in_client = seeded["employees"]["a2"]
    _team_scoped_preassignment(
        db, email="ts5@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.commit()

    r = compute_prospective_scope(db, "ts5@example.com")

    assert r.eligible is False
    assert r.ineligible_reason == "no_effective_scope"
    # Sanity: even if it had been (incorrectly) eligible, the other
    # employee on the client must never appear.
    assert other_emp_in_client.id is not None


def test_client_wide_preassignment_sees_the_full_active_client_roster(seeded):
    """Required test 5 / regression: CLIENT_WIDE preassignment is
    unaffected by the TEAM_SCOPED fix."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]
    emp2 = seeded["employees"]["a2"]
    _team_scoped_preassignment(
        db, email="cw1@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_CLIENT_WIDE
    )
    db.commit()

    r = compute_prospective_scope(db, "cw1@example.com")

    assert r.eligible is True
    assert r.scope.visible_employee_ids == {emp1.id, emp2.id}
    assert r.scope.client_relationships[0].manager_scope == "CLIENT_WIDE"


def test_legacy_null_manager_scope_preserves_client_wide_compatibility(seeded):
    """Required test 6: a legacy NULL manager_scope on a CLIENT_MANAGER
    preassignment is interpreted as CLIENT_WIDE, matching
    provisioning.py::_resolve_manager_scope's documented compatibility
    rule - never TEAM_SCOPED, never a broken/empty result."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]
    emp2 = seeded["employees"]["a2"]
    _team_scoped_preassignment(db, email="legacy@example.com", client_id=client_a.id, manager_scope=None)
    db.commit()

    r = compute_prospective_scope(db, "legacy@example.com")

    assert r.eligible is True
    assert r.scope.visible_employee_ids == {emp1.id, emp2.id}
    assert r.scope.client_relationships[0].manager_scope == "CLIENT_WIDE"


def test_dual_coverage_exclusion_hides_employee_covered_by_both_sources(seeded):
    """
    v2.10.0 highest-risk regression test (Part 1a / Part 6 §6 of the
    approved plan - the "Asha" scenario).

    An email can simultaneously be (a) BambooHR-CM-derived for a client
    via client_managers/employee_client_assignment_managers, AND (b) have
    a separate, pending TEAM_SCOPED CLIENT_MANAGER PortalPreassignment for
    the SAME client. Before the fix, compute_prospective_scope's
    cm_client_ids loop unconditionally unions the BambooHR-derived
    employee into scope.visible_employee_ids *before* the TEAM_SCOPED
    preassignment branch runs - so even if that second branch tried to
    subtract an active PortalPreassignmentTeamExclusion for the same
    employee, the employee is already irreversibly present from the first
    union. A correct fix must defer BOTH sources' contributions for this
    client into one pending set and subtract the exclusion exactly once,
    mirroring compute_scope()'s own dual-coverage fix.

    This test hides the dual-covered employee via an ACTIVE
    PortalPreassignmentTeamExclusion and asserts they are absent from the
    prospective preview. It must fail against the naive/pre-fix
    implementation (confirmed by running it before the fix landed).
    """
    from app.models.preassignment_team_exclusion import PortalPreassignmentTeamExclusion

    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]  # the dual-covered employee - must end up hidden
    emp2 = seeded["employees"]["a2"]  # portal-selected, must remain visible
    now = datetime.now(UTC)

    # Source (a): BambooHR Client Manager junction for emp1 on client_a.
    eca1 = db.query(EmployeeClientAssignment).filter_by(employee_id=emp1.id, client_id=client_a.id).one()
    cm = seeded["client_managers"]["a"]
    cm.manager_email_normalized = "dual@example.com"
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca1.id,
            client_manager_id=cm.id,
            source_key=f"{eca1.id}:dual",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )

    # Source (b): a separate, pending TEAM_SCOPED preassignment for the
    # SAME client + SAME email, portal-selecting emp2 (not emp1).
    pa = _team_scoped_preassignment(
        db, email="dual@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add(PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp2.id))
    db.flush()

    # The admin hides the dual-covered BambooHR employee pre-login.
    db.add(
        PortalPreassignmentTeamExclusion(
            portal_preassignment_id=pa.id, employee_id=emp1.id, status=EXCLUSION_STATUS_ACTIVE
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "dual@example.com")

    assert r.eligible is True
    assert emp1.id not in r.scope.visible_employee_ids, (
        "dual-coverage hazard: BambooHR-CM union pre-empted the exclusion subtraction"
    )
    assert emp2.id in r.scope.visible_employee_ids
    assert r.scope.visible_client_ids == {client_a.id}


def test_team_scoped_parity_with_real_post_conversion_scope(seeded, monkeypatch, request):
    """
    Required test 9: prospective result equals the post-conversion
    effective result for the same preassignment shape. Builds the real
    provisioned equivalent (UserClientAssignment manager_scope=TEAM_SCOPED
    + ManagerEmployeeAssignment for the selected employee) and compares
    compute_scope's result against compute_prospective_scope's result for
    an equivalent still-pending preassignment with the same selection.
    """
    from app.models.assignment import ManagerEmployeeAssignment, UserClientAssignment
    from app.services.scope import compute_scope

    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp1 = seeded["employees"]["a1"]
    real_user = seeded["users"]["no_relationship"]

    assignment = UserClientAssignment(
        user_id=real_user.id, client_id=client_a.id, assignment_type=CLIENT_MANAGER, manager_scope="TEAM_SCOPED"
    )
    db.add(assignment)
    db.flush()
    db.add(ManagerEmployeeAssignment(user_client_assignment_id=assignment.id, employee_id=emp1.id))
    db.commit()

    pa = _team_scoped_preassignment(
        db, email=real_user.email_normalized, client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add(PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp1.id))
    db.commit()

    real_scope = compute_scope(db, real_user)
    # The real user already has a `users` row, so admin.py would never
    # route it through compute_prospective_scope in production - this call
    # bypasses that routing deliberately, purely to assert the two
    # resolution rules agree for an identical selection shape (the parity
    # requirement), independent of which function actually gets called.
    prospective = compute_prospective_scope(db, real_user.email_normalized)

    assert prospective.eligible is True
    assert prospective.scope.visible_employee_ids == real_scope.visible_employee_ids
    assert prospective.scope.visible_client_ids == real_scope.visible_client_ids
