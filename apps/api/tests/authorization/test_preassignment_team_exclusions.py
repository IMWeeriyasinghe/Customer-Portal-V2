"""
Pre-login ("prospective") Team Visibility hide/restore/exclusion lifecycle
(v2.10.0, Part 1a of the approved plan). Covers:

- hide/restore repository behaviour (eligibility gate, idempotency)
- the full preassignment-lifecycle matrix (client change / role change /
  scope change each invalidate exclusions; the reverse direction never
  auto-restores; a plain team-replace leaves exclusions untouched)
- carry-forward at real first-login conversion (valid exclusion becomes a
  real TeamMemberExclusion; a stale one is skipped and audited, never
  blocks conversion)

Reuses the shared `seeded` fixture and `_team_scoped_preassignment` helper
from test_prospective_scope.py (same package) rather than duplicating
fixture setup.
"""

from datetime import UTC, datetime

import pytest

from app.models.assignment import CLIENT_MANAGER, UserClientAssignment
from app.models.audit import AuditEvent
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.preassignment import (
    MANAGER_SCOPE_CLIENT_WIDE,
    MANAGER_SCOPE_TEAM_SCOPED,
    STATUS_REJECTED,
    PortalPreassignment,
    PortalPreassignmentEmployeeAssignment,
)
from app.models.preassignment_team_exclusion import (
    EXCLUSION_STATUS_ACTIVE,
    EXCLUSION_STATUS_RESTORED,
    PortalPreassignmentTeamExclusion,
)
from app.models.team_member_override import TeamMemberExclusion
from app.repositories.preassignment_team_exclusions import (
    NotProspectiveBambooDerivedError,
    PreassignmentNotEditableError,
    hide_preassignment_team_member,
    list_preassignment_effective_team,
    restore_preassignment_team_member,
)
from app.repositories.preassignments import create_preassignment, update_pending_team
from app.services.provisioning import get_or_provision_user
from tests.authorization.test_prospective_scope import _team_scoped_preassignment


def _link_bamboo_manager(db, *, client, email_normalized, employee_client_assignment, key: str):
    now = datetime.now(UTC)
    cm = ClientManager(
        client_id=client.id,
        manager_name="Prospective Manager",
        manager_email=email_normalized,
        manager_email_normalized=email_normalized,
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


# --------------------------------------------------------------------------- #
# hide / restore eligibility + idempotency                                   #
# --------------------------------------------------------------------------- #


def test_hide_requires_currently_bamboo_derived_employee(seeded):
    """Hide is reserved for a currently-eligible BambooHR-derived target - a
    portal-only selection has no BambooHR relationship for a hide to act on."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp = seeded["employees"]["a1"]  # no bamboo junction for this email
    pa = _team_scoped_preassignment(
        db, email="hide1@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.add(PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pa.id, employee_id=emp.id))
    db.commit()

    with pytest.raises(NotProspectiveBambooDerivedError):
        hide_preassignment_team_member(
            db, portal_preassignment_id=pa.id, employee_id=emp.id, actor_user_id=seeded["users"]["admin"].id
        )


def test_hide_then_restore_round_trip(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp = seeded["employees"]["a1"]
    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=emp.id, client_id=client_a.id).one()
    _link_bamboo_manager(
        db, client=client_a, email_normalized="hide2@example.com", employee_client_assignment=eca, key="h2"
    )

    pa = _team_scoped_preassignment(
        db, email="hide2@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.commit()
    admin_id = seeded["users"]["admin"].id

    row, created = hide_preassignment_team_member(
        db, portal_preassignment_id=pa.id, employee_id=emp.id, actor_user_id=admin_id, reason="test hide"
    )
    assert created is True
    assert row.status == EXCLUSION_STATUS_ACTIVE

    members = {m.employee_id: m for m in list_preassignment_effective_team(db, portal_preassignment_id=pa.id)}
    assert members[emp.id].hidden is True
    assert members[emp.id].effective_visible is False

    # Idempotent re-hide: no duplicate row, created=False.
    row2, created2 = hide_preassignment_team_member(
        db, portal_preassignment_id=pa.id, employee_id=emp.id, actor_user_id=admin_id
    )
    assert created2 is False
    assert row2.id == row.id

    restored = restore_preassignment_team_member(db, exclusion_id=row.id, actor_user_id=admin_id)
    assert restored.status == EXCLUSION_STATUS_RESTORED
    assert restored.restored_by_user_id == admin_id

    members2 = {m.employee_id: m for m in list_preassignment_effective_team(db, portal_preassignment_id=pa.id)}
    assert members2[emp.id].hidden is False
    assert members2[emp.id].effective_visible is True

    # Idempotent restore-again: no-op, status stays RESTORED.
    restored_again = restore_preassignment_team_member(db, exclusion_id=row.id, actor_user_id=admin_id)
    assert restored_again.status == EXCLUSION_STATUS_RESTORED


def test_hide_rejected_on_client_wide_preassignment(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp = seeded["employees"]["a1"]
    pa = _team_scoped_preassignment(
        db, email="hide3@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_CLIENT_WIDE
    )
    db.commit()
    with pytest.raises(PreassignmentNotEditableError):
        hide_preassignment_team_member(
            db, portal_preassignment_id=pa.id, employee_id=emp.id, actor_user_id=seeded["users"]["admin"].id
        )


# --------------------------------------------------------------------------- #
# Lifecycle matrix (Part 1a's table)                                         #
# --------------------------------------------------------------------------- #


def _hide_valid(db, *, pa, emp, client, email, admin_id, suffix):
    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=emp.id, client_id=client.id).one()
    _link_bamboo_manager(db, client=client, email_normalized=email, employee_client_assignment=eca, key=suffix)
    db.commit()
    row, _ = hide_preassignment_team_member(
        db, portal_preassignment_id=pa.id, employee_id=emp.id, actor_user_id=admin_id
    )
    return row


def test_client_change_via_upsert_revokes_active_exclusions(seeded):
    db = seeded["db"]
    client_a, client_b = seeded["clients"]["a"], seeded["clients"]["b"]
    emp_a1 = seeded["employees"]["a1"]
    email = "lifecycle.client@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    exclusion = _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="cc1")
    assert exclusion.status == EXCLUSION_STATUS_ACTIVE

    # Re-POST with a DIFFERENT client -> the upsert-by-email path, client change.
    emp_b1 = seeded["employees"]["b1"]
    create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_b.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_b1.id],
    )
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_RESTORED
    assert exclusion.restored_by_user_id is None  # system-triggered, not an admin click


def test_role_change_away_from_client_manager_revokes_active_exclusions(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1 = seeded["employees"]["a1"]
    email = "lifecycle.role@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    exclusion = _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="rc1")

    create_preassignment(db, email=email, intended_role="CLIENT_USER", client_id_hint=client_a.id)
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_RESTORED
    assert exclusion.restored_by_user_id is None


def test_team_scoped_to_client_wide_revokes_active_exclusions(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1 = seeded["employees"]["a1"]
    email = "lifecycle.scope@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    exclusion = _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="sc1")

    update_pending_team(
        db, preassignment=pa, manager_scope=MANAGER_SCOPE_CLIENT_WIDE, employee_ids=[], actor_user_id=admin_id
    )
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_RESTORED
    assert exclusion.restored_by_user_id is None


def test_client_wide_to_team_scoped_does_not_restore_old_exclusions(seeded):
    """The admin must reselect/re-hide from scratch - no auto-restore either way."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1 = seeded["employees"]["a1"]
    email = "lifecycle.reverse@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    exclusion = _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="rev1")
    update_pending_team(
        db, preassignment=pa, manager_scope=MANAGER_SCOPE_CLIENT_WIDE, employee_ids=[], actor_user_id=admin_id
    )
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_RESTORED

    # Back to TEAM_SCOPED - the old exclusion stays RESTORED (not reactivated).
    update_pending_team(
        db,
        preassignment=pa,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
        actor_user_id=admin_id,
    )
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_RESTORED


def test_team_replace_without_scope_change_leaves_exclusions_untouched(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1, emp_a2 = seeded["employees"]["a1"], seeded["employees"]["a2"]
    email = "lifecycle.noop@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    exclusion = _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="noop1")

    # Replace the portal-selected roster (add emp_a2) - scope/client/role unchanged.
    update_pending_team(
        db,
        preassignment=pa,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id, emp_a2.id],
        actor_user_id=admin_id,
    )
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_ACTIVE  # untouched


def test_rejected_preassignment_leaves_exclusion_rows_as_is(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1 = seeded["employees"]["a1"]
    email = "lifecycle.rejected@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    exclusion = _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="rej1")

    pa.status = STATUS_REJECTED
    db.commit()
    db.refresh(exclusion)
    assert exclusion.status == EXCLUSION_STATUS_ACTIVE  # flip-only on the parent, child rows untouched


def test_duplicate_preassignment_row_for_same_email_starts_with_zero_inherited_exclusions(seeded):
    """
    Confirmed-clean by construction (approved plan, Part 1a): a genuinely
    new PortalPreassignment row (a distinct PK) can never inherit another
    row's exclusion rows, because PortalPreassignmentTeamExclusion is FK'd
    to the specific portal_preassignment_id that was ACTIVE at hide time.
    (create_preassignment's own public upsert-by-email path always
    reuses/finds the existing row regardless of status - see that
    function's own "unordered/status-agnostic" lookup, a narrow,
    pre-existing, out-of-scope-for-this-release gap the plan calls out
    separately - so two real, distinct PortalPreassignment PKs for the
    same email are only reachable the way this test constructs them
    directly, not through create_preassignment twice.)
    """
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1 = seeded["employees"]["a1"]
    email = "lifecycle.dup@example.com"
    admin_id = seeded["users"]["admin"].id

    pa1 = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a1.id],
    )
    _hide_valid(db, pa=pa1, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="dup1")

    pa2 = PortalPreassignment(
        email=email,
        email_normalized=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=str(client_a.id),
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        status=STATUS_REJECTED,
        mode="ADD",
    )
    db.add(pa2)
    db.commit()

    assert pa2.id != pa1.id
    new_row_exclusions = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(PortalPreassignmentTeamExclusion.portal_preassignment_id == pa2.id)
        .count()
    )
    assert new_row_exclusions == 0


# --------------------------------------------------------------------------- #
# Carry-forward at real first-login conversion                               #
# --------------------------------------------------------------------------- #


def test_valid_exclusion_carries_forward_to_a_real_team_member_exclusion(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1, emp_a2 = seeded["employees"]["a1"], seeded["employees"]["a2"]
    email = "carry.valid@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a2.id],
    )
    exclusion = _hide_valid(
        db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="carry1"
    )
    assert exclusion.status == EXCLUSION_STATUS_ACTIVE

    user = get_or_provision_user(db, entra_object_id="carry-valid-oid", email=email, display_name="Carry Valid")
    assignment = db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id).one()

    real_exclusion = (
        db.query(TeamMemberExclusion)
        .filter(
            TeamMemberExclusion.user_client_assignment_id == assignment.id,
            TeamMemberExclusion.employee_id == emp_a1.id,
        )
        .one_or_none()
    )
    assert real_exclusion is not None
    assert real_exclusion.status == EXCLUSION_STATUS_ACTIVE

    audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "team_member_exclusion.carried_forward")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.details["employee_id"] == str(emp_a1.id)
    assert audit.details["source_portal_preassignment_team_exclusion_id"] == str(exclusion.id)


def test_stale_exclusion_is_skipped_and_audited_never_blocks_conversion(seeded):
    """An exclusion whose target drifted off BambooHR before conversion is
    skipped (audited), never carried forward, and never blocks conversion."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a1, emp_a2 = seeded["employees"]["a1"], seeded["employees"]["a2"]
    email = "carry.stale@example.com"
    admin_id = seeded["users"]["admin"].id

    pa = create_preassignment(
        db,
        email=email,
        intended_role=CLIENT_MANAGER,
        client_id_hint=client_a.id,
        manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
        employee_ids=[emp_a2.id],
    )
    _hide_valid(db, pa=pa, emp=emp_a1, client=client_a, email=email, admin_id=admin_id, suffix="stale1")

    # Simulate BambooHR drift: the junction that made emp_a1 eligible is
    # removed/deactivated before the person ever logs in.
    junction = (
        db.query(EmployeeClientAssignmentManager)
        .join(ClientManager, ClientManager.id == EmployeeClientAssignmentManager.client_manager_id)
        .filter(ClientManager.manager_email_normalized == email)
        .one()
    )
    junction.is_current = False
    db.commit()

    user = get_or_provision_user(db, entra_object_id="carry-stale-oid", email=email, display_name="Carry Stale")
    assignment = db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id).one()
    assert assignment is not None  # conversion was NOT blocked

    real_exclusion = (
        db.query(TeamMemberExclusion)
        .filter(
            TeamMemberExclusion.user_client_assignment_id == assignment.id,
            TeamMemberExclusion.employee_id == emp_a1.id,
        )
        .one_or_none()
    )
    assert real_exclusion is None  # never carried forward

    audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "preassignment_team_exclusion.carry_forward_skipped_stale")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.details["employee_id"] == str(emp_a1.id)
    assert audit.details["reason"] == "no_longer_bamboo_derived_for_client"
