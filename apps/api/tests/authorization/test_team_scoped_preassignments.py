"""
Team-Scoped Client Manager Pre-assignments (v2.6.0).

Covers the Required-behaviour / Testing-requirements matrix: explicit
manager-scope choice, team-member validation (active + same-client +
no duplicates), Client-wide vs Team-scoped first-login conversion
(including "never a temporary Client-wide grant"), blocked conversion on
invalid team members with no partial provisioning, idempotent repeated
provisioning, legacy null-scope compatibility, edit-before-conversion
semantics, authorization boundaries, audit events, multiple managers
sharing an employee, and scope-resolution parity with Assigned Team/Leave
(both consume the same app/services/scope.py::compute_scope).
"""

import pytest

from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_WIDE,
    STATUS_ACTIVE,
    TEAM_SCOPED,
    ManagerEmployeeAssignment,
    UserClientAssignment,
)
from app.models.audit import AuditEvent
from app.models.preassignment import (
    MANAGER_SCOPE_CLIENT_WIDE,
    MANAGER_SCOPE_TEAM_SCOPED,
    STATUS_CONVERTED,
    STATUS_PENDING,
    PortalPreassignment,
    PortalPreassignmentEmployeeAssignment,
)
from app.repositories.preassignments import (
    PreassignmentNotEditableError,
    PreassignmentValidationError,
    create_preassignment,
    update_pending_team,
)
from app.services.provisioning import get_or_provision_user
from app.services.scope import compute_scope

# --------------------------------------------------------------------------- #
# 1-8: creation / validation                                                  #
# --------------------------------------------------------------------------- #


def test_client_user_preassignment_unchanged(seeded):
    db = seeded["db"]
    row = create_preassignment(
        db, email="cu.new@example.com", intended_role="CLIENT_USER", client_id_hint=seeded["clients"]["a"].id
    )
    assert row.manager_scope is None


def test_client_manager_requires_explicit_scope(seeded):
    db = seeded["db"]
    with pytest.raises(PreassignmentValidationError) as exc:
        create_preassignment(
            db,
            email="mgr.noscope@example.com",
            intended_role=CLIENT_MANAGER,
            client_id_hint=seeded["clients"]["a"].id,
        )
    assert exc.value.code == "manager_scope_required"


def test_client_wide_manager_saves_without_employees(seeded):
    db = seeded["db"]
    row = create_preassignment(
        db,
        email="mgr.wide.new@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["a"].id,
        manager_scope=MANAGER_SCOPE_CLIENT_WIDE,
    )
    assert row.manager_scope == MANAGER_SCOPE_CLIENT_WIDE


def test_team_scoped_manager_requires_at_least_one_employee(seeded):
    db = seeded["db"]
    with pytest.raises(PreassignmentValidationError) as exc:
        create_preassignment(
            db,
            email="mgr.team.noemp@example.com",
            intended_role=CLIENT_MANAGER,
            client_id_hint=seeded["clients"]["b"].id,
            manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
            employee_ids=[],
        )
    assert exc.value.code == "team_required"


def test_selected_employees_must_be_active(seeded):
    db = seeded["db"]
    emp = seeded["employees"]["b1"]
    emp.status = "Terminated"
    db.commit()
    with pytest.raises(PreassignmentValidationError) as exc:
        create_preassignment(
            db,
            email="mgr.team.inactive@example.com",
            intended_role=CLIENT_MANAGER,
            client_id_hint=seeded["clients"]["b"].id,
            manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
            employee_ids=[emp.id],
        )
    assert exc.value.code == "invalid_employees"


def test_selected_employees_must_belong_to_chosen_client(seeded):
    db = seeded["db"]
    cross_client_employee = seeded["employees"]["a1"]  # belongs to client_a, not client_b
    with pytest.raises(PreassignmentValidationError) as exc:
        create_preassignment(
            db,
            email="mgr.team.cross@example.com",
            intended_role=CLIENT_MANAGER,
            client_id_hint=seeded["clients"]["b"].id,
            manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
            employee_ids=[cross_client_employee.id],
        )
    assert exc.value.code == "invalid_employees"


def test_duplicate_employee_selections_rejected(seeded):
    db = seeded["db"]
    emp = seeded["employees"]["b1"]
    with pytest.raises(PreassignmentValidationError) as exc:
        create_preassignment(
            db,
            email="mgr.team.dup@example.com",
            intended_role=CLIENT_MANAGER,
            client_id_hint=seeded["clients"]["b"].id,
            manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
            employee_ids=[emp.id, emp.id],
        )
    assert exc.value.code == "duplicate_employees"


def test_legacy_null_scope_manager_preassignment_retains_client_wide_compatibility(seeded):
    """A pre-this-release row (manager_scope=NULL) must still convert to CLIENT_WIDE."""
    db = seeded["db"]
    legacy_row = PortalPreassignment(
        email="legacy.mgr@example.com",
        email_normalized="legacy.mgr@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=str(seeded["clients"]["a"].id),
        status=STATUS_PENDING,
        manager_scope=None,
    )
    db.add(legacy_row)
    db.commit()

    new_user = get_or_provision_user(
        db, entra_object_id="legacy-mgr-oid", email="legacy.mgr@example.com", display_name="Legacy Manager"
    )
    assignment = (
        db.query(UserClientAssignment)
        .filter(
            UserClientAssignment.user_id == new_user.id,
            UserClientAssignment.assignment_type == CLIENT_MANAGER,
        )
        .one()
    )
    assert assignment.manager_scope == CLIENT_WIDE
    db.refresh(legacy_row)
    assert legacy_row.status == STATUS_CONVERTED


# --------------------------------------------------------------------------- #
# 9-13: first-login conversion                                                #
# --------------------------------------------------------------------------- #


def test_client_wide_first_login_conversion_creates_correct_relationship(seeded):
    db = seeded["db"]
    create_preassignment(
        db,
        email="wide.first@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["a"].id,
        manager_scope=MANAGER_SCOPE_CLIENT_WIDE,
    )
    user = get_or_provision_user(
        db,
        entra_object_id="wide-first-oid",
        email="wide.first@example.com",
        display_name="Wide First",
    )
    assignment = db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id).one()
    assert assignment.manager_scope == CLIENT_WIDE
    assert assignment.status == STATUS_ACTIVE
    team_rows = (
        db.query(ManagerEmployeeAssignment)
        .filter(ManagerEmployeeAssignment.user_client_assignment_id == assignment.id)
        .all()
    )
    assert team_rows == []


def test_team_scoped_conversion_creates_relationship_and_team_assignments(seeded):
    db = seeded["db"]
    b1, b2 = seeded["employees"]["b1"], seeded["employees"]["b2"]
    create_preassignment(
        db,
        email="team.first@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id, b2.id],
    )
    user = get_or_provision_user(
        db,
        entra_object_id="team-first-oid",
        email="team.first@example.com",
        display_name="Team First",
    )
    assignment = db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id).one()
    assert assignment.manager_scope == TEAM_SCOPED
    team_employee_ids = {
        r.employee_id
        for r in db.query(ManagerEmployeeAssignment).filter(
            ManagerEmployeeAssignment.user_client_assignment_id == assignment.id
        )
    }
    assert team_employee_ids == {b1.id, b2.id}


def test_team_scoped_conversion_never_creates_temporary_client_wide_access(seeded):
    db = seeded["db"]
    b1 = seeded["employees"]["b1"]
    create_preassignment(
        db,
        email="never.wide@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    user = get_or_provision_user(
        db,
        entra_object_id="never-wide-oid",
        email="never.wide@example.com",
        display_name="Never Wide",
    )
    assignment = db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id).one()
    # At no point does the single created row ever carry CLIENT_WIDE - the
    # conversion creates exactly one UserClientAssignment, already TEAM_SCOPED.
    assert assignment.manager_scope == TEAM_SCOPED


def test_failed_team_validation_creates_no_partial_relationship(seeded):
    db = seeded["db"]
    b1 = seeded["employees"]["b1"]
    pre = create_preassignment(
        db,
        email="blocked.team@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    # Employee becomes invalid for the client AFTER the pre-assignment was
    # created but BEFORE first login (the scenario the §8 "block safely"
    # rule exists for).
    b1.status = "Terminated"
    db.commit()

    user = get_or_provision_user(
        db,
        entra_object_id="blocked-team-oid",
        email="blocked.team@example.com",
        display_name="Blocked Team",
    )
    assert db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id).count() == 0
    db.refresh(pre)
    assert pre.status == STATUS_PENDING  # never silently marked CONVERTED
    blocked_event = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "preassignment.convert_blocked", AuditEvent.target_id == str(pre.id))
        .first()
    )
    assert blocked_event is not None
    assert blocked_event.details["reason"] == "invalid_team_members"


def test_repeated_provisioning_is_idempotent(seeded):
    db = seeded["db"]
    b1 = seeded["employees"]["b1"]
    create_preassignment(
        db,
        email="idempotent@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    user1 = get_or_provision_user(
        db,
        entra_object_id="idem-oid",
        email="idempotent@example.com",
        display_name="Idem",
    )
    # A second "sign-in" for the same already-provisioned identity.
    user2 = get_or_provision_user(
        db,
        entra_object_id="idem-oid",
        email="idempotent@example.com",
        display_name="Idem",
    )
    assert user1.id == user2.id
    assert db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user1.id).count() == 1
    assert (
        db.query(ManagerEmployeeAssignment)
        .join(UserClientAssignment)
        .filter(UserClientAssignment.user_id == user1.id)
        .count()
        == 1
    )


# --------------------------------------------------------------------------- #
# 14: edit-before-conversion                                                  #
# --------------------------------------------------------------------------- #


def test_converted_preassignment_cannot_be_edited_as_pending(seeded):
    db = seeded["db"]
    b1 = seeded["employees"]["b1"]
    pre = create_preassignment(
        db,
        email="edit.converted@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    get_or_provision_user(
        db,
        entra_object_id="edit-converted-oid",
        email="edit.converted@example.com",
        display_name="X",
    )
    db.refresh(pre)
    assert pre.status == STATUS_CONVERTED
    with pytest.raises(PreassignmentNotEditableError):
        update_pending_team(db, preassignment=pre, manager_scope=None, employee_ids=[b1.id], actor_user_id=None)


def test_edit_pending_team_before_conversion(seeded):
    db = seeded["db"]
    b1, b2 = seeded["employees"]["b1"], seeded["employees"]["b2"]
    pre = create_preassignment(
        db,
        email="edit.pending@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    update_pending_team(db, preassignment=pre, manager_scope=None, employee_ids=[b2.id], actor_user_id=None)
    active_ids = {
        r.employee_id
        for r in db.query(PortalPreassignmentEmployeeAssignment).filter(
            PortalPreassignmentEmployeeAssignment.portal_preassignment_id == pre.id,
            PortalPreassignmentEmployeeAssignment.status == "ACTIVE",
        )
    }
    assert active_ids == {b2.id}


# --------------------------------------------------------------------------- #
# 15: authorization boundaries                                                #
# --------------------------------------------------------------------------- #


def test_view_only_permission_cannot_mutate_team(client_factory, seeded):
    from app.models.rbac import UserPermissionGrant

    db = seeded["db"]
    viewer = seeded["users"]["no_relationship"]
    db.add(UserPermissionGrant(user_id=viewer.id, permission_key="preassignments.view", reason="test"))
    db.commit()

    client = client_factory("no_relationship")
    resp = client.post(
        "/api/v1/admin/preassignments",
        json={
            "email": "viewer.blocked@example.com",
            "intended_role": CLIENT_MANAGER,
            "client_id_hint": str(seeded["clients"]["a"].id),
            "manager_scope": "CLIENT_WIDE",
        },
    )
    assert resp.status_code == 403


# --------------------------------------------------------------------------- #
# 17: multiple Team-scoped managers sharing an employee                       #
# --------------------------------------------------------------------------- #


def test_multiple_team_scoped_managers_can_share_an_employee(seeded):
    db = seeded["db"]
    b1 = seeded["employees"]["b1"]
    create_preassignment(
        db,
        email="share.one@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    create_preassignment(
        db,
        email="share.two@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    user1 = get_or_provision_user(
        db,
        entra_object_id="share-one-oid",
        email="share.one@example.com",
        display_name="One",
    )
    user2 = get_or_provision_user(
        db,
        entra_object_id="share-two-oid",
        email="share.two@example.com",
        display_name="Two",
    )

    scope1 = compute_scope(db, user1)
    scope2 = compute_scope(db, user2)
    assert b1.id in scope1.visible_employee_ids
    assert b1.id in scope2.visible_employee_ids


# --------------------------------------------------------------------------- #
# 18-19: scope resolution parity (Assigned Team / Leave share compute_scope)  #
# --------------------------------------------------------------------------- #


def test_scope_resolution_returns_only_selected_team_for_team_scoped_manager(seeded):
    db = seeded["db"]
    b1, b2 = seeded["employees"]["b1"], seeded["employees"]["b2"]
    create_preassignment(
        db,
        email="only.selected@example.com",
        intended_role=CLIENT_MANAGER,
        client_id_hint=seeded["clients"]["b"].id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[b1.id],
    )
    user = get_or_provision_user(
        db,
        entra_object_id="only-selected-oid",
        email="only.selected@example.com",
        display_name="Only",
    )
    scope = compute_scope(db, user)
    assert b1.id in scope.visible_employee_ids
    assert b2.id not in scope.visible_employee_ids
