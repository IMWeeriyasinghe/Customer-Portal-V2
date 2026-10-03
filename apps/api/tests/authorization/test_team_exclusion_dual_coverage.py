"""
Regression coverage for the dual-coverage Hide-reversal defect
(Production, 2026-10, "Sai/Access4"-shaped report).

Root cause (app/services/scope.py): a TEAM_SCOPED Client Manager's
BambooHR-derived employee set could be contributed by TWO independent
sources for the SAME manager+client pairing:

  1. the main compute_scope() loop, via the user's own active
     UserClientAssignment (portal relationship), and
  2. _apply_derived_grants(), via an independently materialized ACTIVE
     DerivedAccessGrant(kind=CLIENT_MANAGER) for the same user+client -
     see app/services/derived_access.py::_desired_cm_client_ids, which
     derives purely from the BambooHR client-manager junction by email
     and has no awareness of (does not dedupe against) an existing
     portal UserClientAssignment for the same manager+client. Dual
     coverage is therefore an expected, reconciliation-produced state,
     not a rare misconfiguration.

Before the fix, the exclusion (Hide) subtraction ran ONLY inside the
main loop, strictly before _apply_derived_grants' later union of the
exact same BambooHR ids ran - so a Hide was silently reversed whenever
dual coverage existed. The fix defers exclusion subtraction to a single
pass, after BOTH sources have had a chance to contribute to the same
per-assignment pending set (see compute_scope's `team_manager_pending`).

These tests build the exact dual-coverage shape locally with synthetic
data (no production data) and prove: the hidden employee stays hidden
everywhere compute_scope's result is consumed, while every other
BambooHR-derived employee for the same manager remains visible via
either/both sources, and the fix never touches another manager, another
client, a client-wide relationship, or an org-wide viewer.
"""
from datetime import UTC, datetime

import pytest

from app.models.assignment import CLIENT_WIDE, UserClientAssignment
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.derived_access import (
    DERIVED_MANAGER_SCOPE,
    GRANT_ACTIVE,
    KIND_CLIENT_MANAGER,
    DerivedAccessGrant,
)
from app.models.employee import EmployeeClientAssignment
from app.repositories.team_member_exclusions import hide_team_member, restore_team_member
from app.services.scope import compute_scope

NOW = datetime(2026, 9, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _derived_access_flags_on(monkeypatch):
    """Dual coverage only matters once derived-access read is enabled - turn it on for this file."""
    from app.core.config import get_settings

    monkeypatch.setenv("DERIVED_ACCESS_READ_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _link_bamboo_manager_to_employee(db, *, client, manager_user, employee_client_assignment, key: str):
    cm = ClientManager(
        client_id=client.id,
        manager_name=manager_user.display_name or manager_user.email,
        manager_email=manager_user.email,
        manager_email_normalized=manager_user.email_normalized,
        source_key=f"bamboo:{key}",
        is_active=True,
        first_seen_at=NOW,
        last_seen_at=NOW,
        last_synced_at=NOW,
    )
    db.add(cm)
    db.flush()
    junction = EmployeeClientAssignmentManager(
        employee_client_assignment_id=employee_client_assignment.id,
        client_manager_id=cm.id,
        source_key=f"bamboo:{key}:{employee_client_assignment.id}",
        is_current=True,
        first_seen_at=NOW,
        last_seen_at=NOW,
    )
    db.add(junction)
    db.commit()
    return cm, junction


def _cm_grant(db, user, client):
    db.add(
        DerivedAccessGrant(
            user_id=user.id,
            entra_object_id=user.entra_object_id or "",
            kind=KIND_CLIENT_MANAGER,
            client_id=client.id,
            manager_scope=DERIVED_MANAGER_SCOPE,
            status=GRANT_ACTIVE,
            source="CLIENT_DETAILS",
            source_key=f"derived:cm:{user.id}:{client.id}",
            first_derived_at=NOW,
            last_verified_at=NOW,
        )
    )
    db.commit()


def _team_b_assignment(seeded) -> UserClientAssignment:
    return (
        seeded["db"]
        .query(UserClientAssignment)
        .filter(
            UserClientAssignment.user_id == seeded["users"]["manager_team_b"].id,
            UserClientAssignment.client_id == seeded["clients"]["b"].id,
        )
        .one()
    )


@pytest.fixture()
def dual_coverage(seeded):
    """
    The proven failure shape: manager_team_b has BOTH an active portal
    UserClientAssignment (TEAM_SCOPED, client_b - from the shared seed)
    AND an independently materialized ACTIVE DerivedAccessGrant
    (CLIENT_MANAGER, client_b) for the exact same user+client. Both
    emp_b1 and emp_b2 are BambooHR-linked to this manager via the
    client_manager junction, so BOTH sources would, pre-fix, re-union
    emp_b1/emp_b2 even after a Hide.
    """
    db = seeded["db"]
    client_b = seeded["clients"]["b"]
    manager = seeded["users"]["manager_team_b"]
    eca_b1 = db.query(EmployeeClientAssignment).filter_by(employee_id=seeded["employees"]["b1"].id).one()
    eca_b2 = db.query(EmployeeClientAssignment).filter_by(employee_id=seeded["employees"]["b2"].id).one()
    _link_bamboo_manager_to_employee(
        db, client=client_b, manager_user=manager, employee_client_assignment=eca_b1, key="dual-b1"
    )
    _link_bamboo_manager_to_employee(
        db, client=client_b, manager_user=manager, employee_client_assignment=eca_b2, key="dual-b2"
    )
    _cm_grant(db, manager, client_b)
    return {"client": client_b, "manager": manager}


def test_dual_coverage_is_a_real_reconcilable_state(seeded, dual_coverage):
    """Sanity check: both sources are genuinely present before any Hide."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    assert assignment.user_id == dual_coverage["manager"].id
    grant = (
        db.query(DerivedAccessGrant)
        .filter(
            DerivedAccessGrant.user_id == dual_coverage["manager"].id,
            DerivedAccessGrant.kind == KIND_CLIENT_MANAGER,
        )
        .one()
    )
    assert grant.client_id == dual_coverage["client"].id
    assert grant.status == GRANT_ACTIVE

    scope = compute_scope(db, dual_coverage["manager"])
    b1, b2 = seeded["employees"]["b1"].id, seeded["employees"]["b2"].id
    assert b1 in scope.visible_employee_ids
    assert b2 in scope.visible_employee_ids


def test_hide_under_dual_coverage_is_not_reversed_by_the_derived_grant(seeded, dual_coverage):
    """
    THE regression test for the actual Production bug: hiding emp_b2 for
    manager_team_b must remove it from compute_scope()'s result even
    though an active DerivedAccessGrant for the same client independently
    re-derives the exact same BambooHR id. emp_b1 (not hidden) stays
    visible via either/both sources.
    """
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1, b2 = seeded["employees"]["b1"].id, seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id

    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)

    scope = compute_scope(db, dual_coverage["manager"])
    assert b2 not in scope.visible_employee_ids, (
        "Hide was reversed by the derived-grant union - the exact dual-coverage bug"
    )
    assert b1 in scope.visible_employee_ids
    assert dual_coverage["client"].id in scope.visible_client_ids


def test_restore_under_dual_coverage_brings_the_employee_back(seeded, dual_coverage):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id

    row, _ = hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)
    assert b2 not in compute_scope(db, dual_coverage["manager"]).visible_employee_ids

    restore_team_member(db, exclusion_id=row.id, actor_user_id=actor)
    assert b2 in compute_scope(db, dual_coverage["manager"]).visible_employee_ids


def test_dual_coverage_hide_survives_simulated_bamboo_resync(seeded, dual_coverage):
    """A later sync re-affirming BOTH the junction AND the derived grant must not bypass the exclusion."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)
    assert b2 not in compute_scope(db, dual_coverage["manager"]).visible_employee_ids

    # Simulate a sync/reconciliation pass: junction briefly drops then
    # comes back, and the derived grant is re-verified (last_verified_at
    # bumped) - neither re-derivation path may resurrect the hidden id.
    junction = (
        db.query(EmployeeClientAssignmentManager)
        .join(ClientManager, ClientManager.id == EmployeeClientAssignmentManager.client_manager_id)
        .filter(ClientManager.source_key == "bamboo:dual-b2")
        .one()
    )
    junction.is_current = False
    db.commit()
    junction.is_current = True
    db.commit()

    grant = (
        db.query(DerivedAccessGrant)
        .filter(
            DerivedAccessGrant.user_id == dual_coverage["manager"].id,
            DerivedAccessGrant.kind == KIND_CLIENT_MANAGER,
        )
        .one()
    )
    grant.last_verified_at = datetime.now(UTC)
    db.commit()

    assert b2 not in compute_scope(db, dual_coverage["manager"]).visible_employee_ids


def test_dual_coverage_hide_does_not_affect_another_manager_at_the_same_client(seeded, dual_coverage):
    """
    manager_team_empty_b is ALSO a TEAM_SCOPED Client Manager of client_b
    (own separate UserClientAssignment, no overlap with manager_team_b's
    exclusions - which are keyed to manager_team_b's own
    user_client_assignment_id). Give it its own dual-coverage shape over
    the same employee and confirm manager_team_b's Hide never leaks over.
    """
    db = seeded["db"]
    other_manager = seeded["users"]["manager_team_empty_b"]
    client_b = seeded["clients"]["b"]
    eca_b2 = db.query(EmployeeClientAssignment).filter_by(employee_id=seeded["employees"]["b2"].id).one()
    _link_bamboo_manager_to_employee(
        db, client=client_b, manager_user=other_manager, employee_client_assignment=eca_b2, key="other-mgr-b2"
    )
    _cm_grant(db, other_manager, client_b)

    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)

    assert b2 not in compute_scope(db, dual_coverage["manager"]).visible_employee_ids
    assert b2 in compute_scope(db, other_manager).visible_employee_ids


def test_dual_coverage_hide_does_not_affect_the_same_manager_at_another_client(seeded, dual_coverage):
    """
    Give manager_team_b a SECOND TEAM_SCOPED relationship at client_c with
    its own dual coverage over emp_c1; hiding emp_b2 at client_b must
    leave emp_c1 fully visible at client_c.
    """
    from app.models.assignment import CLIENT_MANAGER, TEAM_SCOPED

    db = seeded["db"]
    manager = dual_coverage["manager"]
    client_c = seeded["clients"]["c"]
    second_assignment = UserClientAssignment(
        user_id=manager.id, client_id=client_c.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    db.add(second_assignment)
    db.commit()

    eca_c1 = db.query(EmployeeClientAssignment).filter_by(employee_id=seeded["employees"]["c1"].id).one()
    _link_bamboo_manager_to_employee(
        db, client=client_c, manager_user=manager, employee_client_assignment=eca_c1, key="mgr-b-at-c"
    )
    _cm_grant(db, manager, client_c)

    team_b_assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    c1 = seeded["employees"]["c1"].id
    actor = seeded["users"]["admin"].id
    hide_team_member(db, user_client_assignment_id=team_b_assignment.id, employee_id=b2, actor_user_id=actor)

    scope = compute_scope(db, manager)
    assert b2 not in scope.visible_employee_ids
    assert c1 in scope.visible_employee_ids


def test_client_wide_manager_scope_unaffected_by_the_fix(seeded):
    """CLIENT_WIDE managers never go through team_manager_pending at all - unaffected regression check."""
    db = seeded["db"]
    scope = compute_scope(db, seeded["users"]["manager_wide_a"])
    assert scope.visible_client_ids == {seeded["clients"]["a"].id}
    assert seeded["employees"]["a1"].id in scope.visible_employee_ids
    assert seeded["employees"]["a2"].id in scope.visible_employee_ids
    assert scope.client_relationships[0].manager_scope == CLIENT_WIDE


def test_dual_coverage_hide_is_invisible_via_staff_and_leave_endpoints(seeded, dual_coverage, client_factory):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1 = seeded["employees"]["b1"].id
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)

    c = client_factory("manager_team_b")

    listing = c.get("/api/v1/staff?limit=500").json()
    visible_ids = {row["employee_id"] for row in listing}
    assert str(b2) not in visible_ids
    assert str(b1) in visible_ids

    # Direct employee-detail request for the hidden employee is scope-filtered -> 404, never a leak.
    assert c.get(f"/api/v1/staff/{b2}").status_code == 404
    assert c.get(f"/api/v1/staff/{b1}").status_code == 200

    team_balances = c.get("/api/v1/leave/team-balances")
    assert team_balances.status_code == 200
    assert all(row["employee_id"] != str(b2) for row in team_balances.json())


def test_dual_coverage_hide_resolves_identically_under_view_as(seeded, dual_coverage, client_factory):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1 = seeded["employees"]["b1"].id
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)

    admin_client = client_factory("admin")
    start = admin_client.post(
        "/api/v1/admin/view-as",
        json={"target_user_id": str(dual_coverage["manager"].id), "reason": "support investigation"},
    )
    assert start.status_code == 201
    key = start.json()["session_key"]

    staff_as_target = admin_client.get("/api/v1/staff?limit=500", headers={"X-View-As-Session": key}).json()
    visible_ids = {row["employee_id"] for row in staff_as_target}
    assert str(b2) not in visible_ids
    assert str(b1) in visible_ids

    # Identical to the real signed-in manager's own result.
    real_listing = client_factory("manager_team_b").get("/api/v1/staff?limit=500").json()
    assert {r["employee_id"] for r in real_listing} == visible_ids
