"""
BambooHR Team Defaults with Portal Add/Hide Overrides (v2.7.0).

effective_team = (bamboo_derived UNION portal_added) MINUS portal_hidden,
computed strictly per (user_client_assignment_id) so one manager's
overrides never leak into another's. See app/models/team_member_override.py
and app/services/scope.py's TEAM_SCOPED branch for the implementation.

Uses the shared `seeded` fixture (tests/authorization/conftest.py):
`manager_team_b` is a TEAM_SCOPED Client Manager of client_b, already with
a PORTAL-added emp_b1 (no bamboo junction for client_b in the base
fixture). This file adds a bamboo-sourced ClientManager/junction for
client_b -> emp_b2 locally so both sources are exercised without touching
the shared fixture other tests rely on.
"""
from datetime import UTC, datetime

import pytest

from app.models.assignment import STATUS_ACTIVE, ManagerEmployeeAssignment, UserClientAssignment
from app.models.audit import AuditEvent
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.team_member_override import EXCLUSION_STATUS_ACTIVE, EXCLUSION_STATUS_RESTORED, TeamMemberExclusion
from app.repositories.manager_employee_assignments import add_team_member, revoke_team_member
from app.repositories.team_member_exclusions import (
    CrossClientValidationError,
    InactiveClientError,
    InactiveEmployeeError,
    NotTeamScopedError,
    PortalOnlyMemberError,
    hide_team_member,
    list_effective_team,
    restore_team_member,
)
from app.services.scope import compute_scope


def _link_bamboo_manager_to_employee(db, *, client, manager_user, employee_client_assignment, key: str):
    """Adds a bamboo-sourced ClientManager + junction row, mirroring BambooHR sync's own shape."""
    now = datetime.now(UTC)
    cm = ClientManager(
        client_id=client.id,
        manager_name=manager_user.display_name or manager_user.email,
        manager_email=manager_user.email,
        manager_email_normalized=manager_user.email_normalized,
        source_key=f"bamboo:{key}",
        is_active=True,
        first_seen_at=now,
        last_seen_at=now,
        last_synced_at=now,
    )
    db.add(cm)
    db.flush()
    junction = EmployeeClientAssignmentManager(
        employee_client_assignment_id=employee_client_assignment.id,
        client_manager_id=cm.id,
        source_key=f"bamboo:{key}:{employee_client_assignment.id}",
        is_current=True,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(junction)
    db.commit()
    return cm, junction


@pytest.fixture()
def team_b_bamboo_emp_b2(seeded):
    """Makes emp_b2 BambooHR-derived (only) for manager_team_b's client_b relationship."""
    db = seeded["db"]
    eca_b2 = (
        db.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.employee_id == seeded["employees"]["b2"].id)
        .one()
    )
    cm, junction = _link_bamboo_manager_to_employee(
        db,
        client=seeded["clients"]["b"],
        manager_user=seeded["users"]["manager_team_b"],
        employee_client_assignment=eca_b2,
        key="team-b-emp-b2",
    )
    return {"client_manager": cm, "junction": junction, "eca": eca_b2}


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


# --------------------------------------------------------------------------- #
# Default behaviour / source composition                                     #
# --------------------------------------------------------------------------- #


def test_bamboo_only_member_visible_by_default(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    members = {m.employee_id: m for m in list_effective_team(db, user_client_assignment_id=assignment.id)}
    b2 = seeded["employees"]["b2"].id
    assert members[b2].in_bamboo is True
    assert members[b2].portal_added is False
    assert members[b2].hidden is False
    assert members[b2].source_label == "BambooHR default"

    scope = compute_scope(db, seeded["users"]["manager_team_b"])
    assert b2 in scope.visible_employee_ids


def test_portal_added_only_member_visible(seeded):
    """emp_b1 is added via ManagerEmployeeAssignment in the shared fixture, no bamboo junction."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    members = {m.employee_id: m for m in list_effective_team(db, user_client_assignment_id=assignment.id)}
    b1 = seeded["employees"]["b1"].id
    assert members[b1].in_bamboo is False
    assert members[b1].portal_added is True
    assert members[b1].source_label == "Portal added"

    scope = compute_scope(db, seeded["users"]["manager_team_b"])
    assert b1 in scope.visible_employee_ids


def test_employee_present_through_both_sources_is_not_duplicated(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2)

    members = {m.employee_id: m for m in list_effective_team(db, user_client_assignment_id=assignment.id)}
    assert members[b2].in_bamboo is True
    assert members[b2].portal_added is True
    assert members[b2].source_label == "BambooHR + Portal added"

    scope = compute_scope(db, seeded["users"]["manager_team_b"])
    # A set - no duplication possible, but assert the single membership explicitly.
    assert sum(1 for eid in scope.visible_employee_ids if eid == b2) == 1


# --------------------------------------------------------------------------- #
# Hide / restore                                                             #
# --------------------------------------------------------------------------- #


def test_hide_bamboo_derived_member_removes_visibility_without_touching_source(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id

    row, created = hide_team_member(
        db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=seeded["users"]["admin"].id
    )
    assert created is True
    assert row.status == EXCLUSION_STATUS_ACTIVE

    scope = compute_scope(db, seeded["users"]["manager_team_b"])
    assert b2 not in scope.visible_employee_ids

    # BambooHR's own junction row is completely untouched.
    junction = team_b_bamboo_emp_b2["junction"]
    db.refresh(junction)
    assert junction.is_current is True


def test_hide_dual_source_member_removes_both_sources_from_effective_scope(seeded, team_b_bamboo_emp_b2):
    """Hiding a dual-source (BambooHR + portal-added) employee hides the COMPLETE effective relationship."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2)

    members = {m.employee_id: m for m in list_effective_team(db, user_client_assignment_id=assignment.id)}
    assert members[b2].in_bamboo is True
    assert members[b2].portal_added is True

    _, created = hide_team_member(
        db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=seeded["users"]["admin"].id
    )
    assert created is True

    scope = compute_scope(db, seeded["users"]["manager_team_b"])
    assert b2 not in scope.visible_employee_ids

    members_after = {m.employee_id: m for m in list_effective_team(db, user_client_assignment_id=assignment.id)}
    assert members_after[b2].hidden is True
    assert members_after[b2].effective_visible is False
    assert members_after[b2].source_label == "Hidden by portal"


def test_hide_rejects_portal_only_member(seeded):
    """emp_b1 has no bamboo junction in the base fixture - Hide must be rejected; Remove is the correct action."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1 = seeded["employees"]["b1"].id

    members = {m.employee_id: m for m in list_effective_team(db, user_client_assignment_id=assignment.id)}
    assert members[b1].in_bamboo is False
    assert members[b1].portal_added is True

    with pytest.raises(PortalOnlyMemberError):
        hide_team_member(
            db, user_client_assignment_id=assignment.id, employee_id=b1, actor_user_id=seeded["users"]["admin"].id
        )

    # Rejected hide must not have created any exclusion row or changed visibility.
    assert db.query(TeamMemberExclusion).filter(TeamMemberExclusion.employee_id == b1).count() == 0
    assert b1 in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_portal_only_member_is_removed_via_existing_removal_workflow_not_hide(seeded):
    """The only supported removal path for a portal-only member is the existing MEA revoke endpoint."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1 = seeded["employees"]["b1"].id
    mea = (
        db.query(ManagerEmployeeAssignment)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == assignment.id,
            ManagerEmployeeAssignment.employee_id == b1,
            ManagerEmployeeAssignment.status == STATUS_ACTIVE,
        )
        .one()
    )
    revoke_team_member(db, assignment_id=mea.id)
    assert b1 not in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids
    # No exclusion row was ever involved in removing a portal-only member.
    assert db.query(TeamMemberExclusion).filter(TeamMemberExclusion.employee_id == b1).count() == 0


def test_removing_portal_added_source_from_dual_source_leaves_bamboo_visible_without_exclusion(
    seeded, team_b_bamboo_emp_b2
):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    mea, _ = add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2)

    revoke_team_member(db, assignment_id=mea.id)

    assert db.query(TeamMemberExclusion).filter(TeamMemberExclusion.employee_id == b2).count() == 0
    assert b2 in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_removing_portal_added_source_does_not_bypass_an_active_exclusion(seeded, team_b_bamboo_emp_b2):
    """An active hide on a dual-source member must survive the portal-added half being removed afterward."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    mea, _ = add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2)
    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)
    assert b2 not in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids

    revoke_team_member(db, assignment_id=mea.id)

    # Still hidden - the exclusion is not bypassed just because the
    # portal-added source was separately removed. BambooHR still supplies
    # the relationship, so only Restore can bring it back.
    assert b2 not in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_hide_is_idempotent(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id

    row1, created1 = hide_team_member(
        db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor
    )
    row2, created2 = hide_team_member(
        db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor
    )
    assert created1 is True
    assert created2 is False
    assert row1.id == row2.id
    assert db.query(TeamMemberExclusion).count() == 1


def test_restore_returns_bamboo_visibility_automatically(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id

    row, _ = hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)
    assert b2 not in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids

    restored = restore_team_member(db, exclusion_id=row.id, actor_user_id=actor)
    assert restored.status == EXCLUSION_STATUS_RESTORED
    assert b2 in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_restore_is_idempotent(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    row, _ = hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)
    restore_team_member(db, exclusion_id=row.id, actor_user_id=actor)
    again = restore_team_member(db, exclusion_id=row.id, actor_user_id=actor)
    assert again.status == EXCLUSION_STATUS_RESTORED


def test_hidden_override_survives_bamboo_sync_churn(seeded, team_b_bamboo_emp_b2):
    """Simulates a BambooHR sync re-affirming the junction - the hide must still win."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id
    hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)

    junction = team_b_bamboo_emp_b2["junction"]
    junction.is_current = False  # bamboo temporarily drops it
    db.commit()
    junction.is_current = True  # ...then a later sync re-affirms it
    db.commit()

    assert b2 not in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_bamboo_relationship_removed_while_portal_addition_remains_visible(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2)

    junction = team_b_bamboo_emp_b2["junction"]
    junction.is_current = False
    db.commit()

    assert b2 in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_removing_portal_addition_does_not_remove_bamboo_visibility(seeded, team_b_bamboo_emp_b2):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    mea, _ = add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2)

    revoke_team_member(db, assignment_id=mea.id)

    assert b2 in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


def test_removing_portal_only_addition_removes_visibility(seeded):
    """emp_b1 has no bamboo junction in the base fixture - removing its portal addition hides it."""
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b1 = seeded["employees"]["b1"].id
    existing = (
        db.query(ManagerEmployeeAssignment)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == assignment.id,
            ManagerEmployeeAssignment.employee_id == b1,
            ManagerEmployeeAssignment.status == STATUS_ACTIVE,
        )
        .one()
    )
    revoke_team_member(db, assignment_id=existing.id)
    assert b1 not in compute_scope(db, seeded["users"]["manager_team_b"]).visible_employee_ids


# --------------------------------------------------------------------------- #
# Validation / rejection                                                      #
# --------------------------------------------------------------------------- #


def test_hide_rejects_cross_client_employee(seeded):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    out_of_scope_employee = seeded["employees"]["a1"].id
    with pytest.raises(CrossClientValidationError):
        hide_team_member(
            db,
            user_client_assignment_id=assignment.id,
            employee_id=out_of_scope_employee,
            actor_user_id=seeded["users"]["admin"].id,
        )


def test_hide_rejects_inactive_employee(seeded):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    emp = seeded["employees"]["b2"]
    emp.status = "Terminated"
    db.commit()
    with pytest.raises(InactiveEmployeeError):
        hide_team_member(
            db,
            user_client_assignment_id=assignment.id,
            employee_id=emp.id,
            actor_user_id=seeded["users"]["admin"].id,
        )


def test_hide_rejects_inactive_client(seeded):
    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    seeded["clients"]["b"].is_active = False
    db.commit()
    with pytest.raises(InactiveClientError):
        hide_team_member(
            db,
            user_client_assignment_id=assignment.id,
            employee_id=seeded["employees"]["b2"].id,
            actor_user_id=seeded["users"]["admin"].id,
        )


def test_hide_rejects_client_wide_manager(seeded):
    db = seeded["db"]
    wide_assignment = (
        db.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == seeded["users"]["manager_wide_a"].id)
        .one()
    )
    with pytest.raises(NotTeamScopedError):
        hide_team_member(
            db,
            user_client_assignment_id=wide_assignment.id,
            employee_id=seeded["employees"]["a1"].id,
            actor_user_id=seeded["users"]["admin"].id,
        )


def test_hide_rejects_client_user_relationship(seeded):
    db = seeded["db"]
    cu_assignment = (
        db.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == seeded["users"]["client_user_a"].id)
        .one()
    )
    with pytest.raises(NotTeamScopedError):
        hide_team_member(
            db,
            user_client_assignment_id=cu_assignment.id,
            employee_id=seeded["employees"]["a1"].id,
            actor_user_id=seeded["users"]["admin"].id,
        )


def test_empty_team_scoped_manager_remains_empty_with_no_overrides(seeded):
    db = seeded["db"]
    empty_assignment = (
        db.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == seeded["users"]["manager_team_empty_b"].id)
        .one()
    )
    assert list_effective_team(db, user_client_assignment_id=empty_assignment.id) == []
    scope = compute_scope(db, seeded["users"]["manager_team_empty_b"])
    assert scope.visible_employee_ids == set()


# --------------------------------------------------------------------------- #
# API-level: permissions, audit, idempotency over HTTP                       #
# --------------------------------------------------------------------------- #


def test_hide_endpoint_requires_permission(client_factory, seeded):
    client = client_factory("no_relationship")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(seeded["employees"]["b1"].id)},
    )
    assert resp.status_code == 403


def test_hide_and_restore_endpoints_create_audit_events(client_factory, seeded, team_b_bamboo_emp_b2):
    client = client_factory("admin")
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id

    hide_resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(b2), "reason": "duplicate coverage"},
    )
    assert hide_resp.status_code == 201
    exclusion_id = hide_resp.json()["id"]

    db = seeded["db"]
    hide_event = db.query(AuditEvent).filter(AuditEvent.action == "team_member_exclusion.hide").first()
    assert hide_event is not None
    assert hide_event.details["employee_id"] == str(b2)
    assert hide_event.details["resulting_state"] == "hidden"

    restore_resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/restore",
        json={"employee_id": str(b2)},
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["id"] == exclusion_id

    restore_event = db.query(AuditEvent).filter(AuditEvent.action == "team_member_exclusion.restore").first()
    assert restore_event is not None
    assert restore_event.details["resulting_state"] == "visible"


def test_repeated_hide_requests_are_idempotent_over_http(client_factory, seeded, team_b_bamboo_emp_b2):
    client = client_factory("admin")
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id

    first = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide", json={"employee_id": str(b2)}
    )
    second = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide", json={"employee_id": str(b2)}
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]


def test_effective_team_endpoint_shows_hidden_member_for_restore(client_factory, seeded, team_b_bamboo_emp_b2):
    client = client_factory("admin")
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    client.post(f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide", json={"employee_id": str(b2)})

    resp = client.get(f"/api/v1/admin/manager-employee-assignments/{assignment.id}/effective-team")
    assert resp.status_code == 200
    rows = {r["employee_id"]: r for r in resp.json()}
    assert rows[str(b2)]["hidden"] is True
    assert rows[str(b2)]["effective_visible"] is False
    assert rows[str(b2)]["source_label"] == "Hidden by portal"


def test_cross_client_hide_rejected_over_http(client_factory, seeded):
    client = client_factory("admin")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(seeded["employees"]["a1"].id)},
    )
    assert resp.status_code == 400


def test_portal_only_hide_rejected_over_http_with_400_and_clear_detail(client_factory, seeded):
    """emp_b1 is portal-only (no bamboo junction) - Hide must be rejected with a 400 and a clear detail."""
    client = client_factory("admin")
    assignment = _team_b_assignment(seeded)
    resp = client.post(
        f"/api/v1/admin/manager-employee-assignments/{assignment.id}/hide",
        json={"employee_id": str(seeded["employees"]["b1"].id)},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert "detail" in body
    assert "portal" in body["detail"].lower()
    assert "remove" in body["detail"].lower()

    # No exclusion row was created by the rejected request.
    db = seeded["db"]
    b1 = seeded["employees"]["b1"].id
    assert db.query(TeamMemberExclusion).filter(TeamMemberExclusion.employee_id == b1).count() == 0


# --------------------------------------------------------------------------- #
# One-way BambooHR boundary                                                  #
# --------------------------------------------------------------------------- #


def test_hide_and_restore_never_instantiate_the_bamboo_client(seeded, team_b_bamboo_emp_b2, monkeypatch):
    """
    Hard proof the override actions cannot invoke a BambooHR write
    operation: poison BambooHRClient's constructor so the test fails loudly
    if any code path under test ever tries to talk to BambooHR.
    """
    import app.integrations.bamboo.client as bamboo_client_module

    def _poisoned_init(self, *args, **kwargs):
        raise AssertionError("BambooHRClient must never be instantiated by a portal-override mutation")

    monkeypatch.setattr(bamboo_client_module.BambooHRClient, "__init__", _poisoned_init)

    db = seeded["db"]
    assignment = _team_b_assignment(seeded)
    b2 = seeded["employees"]["b2"].id
    actor = seeded["users"]["admin"].id

    row, _ = hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b2, actor_user_id=actor)
    restore_team_member(db, exclusion_id=row.id, actor_user_id=actor)
    b1 = seeded["employees"]["b1"].id
    mea, _ = add_team_member(db, user_client_assignment_id=assignment.id, employee_id=b1)
    revoke_team_member(db, assignment_id=mea.id)
    with pytest.raises(PortalOnlyMemberError):
        hide_team_member(db, user_client_assignment_id=assignment.id, employee_id=b1, actor_user_id=actor)
    # No assertion needed beyond "did not raise" (other than the expected
    # PortalOnlyMemberError above) - the poisoned constructor would have
    # raised AssertionError instead had any write path been reachable.


def test_team_member_exclusion_model_has_no_bamboo_write_fields(seeded):
    """Static guard: the override table itself has no column that could be mistaken for a BambooHR sync target."""
    from app.models.team_member_override import TeamMemberExclusion

    column_names = {c.name for c in TeamMemberExclusion.__table__.columns}
    assert "bamboo_employee_id" not in column_names
    assert "source" not in column_names  # unlike ManagerEmployeeAssignment, this table has only one source: PORTAL
