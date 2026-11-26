"""
HTTP-level tests for the 3 new pre-login Team Visibility endpoints
(v2.10.0, Part 1a/§8 of the approved plan):

    GET  /admin/preassignments/{id}/effective-team
    POST /admin/preassignments/{id}/hide
    POST /admin/preassignments/{id}/restore

Covers the permission matrix (granular keys, legacy team_assignments.manage
still works, no permission -> 403, unauthenticated -> 401/403), validation
(404 unknown id, 400 not-editable / not-BambooHR-derived), and the audit
events each mutating call records.
"""

from datetime import UTC, datetime

from app.models.audit import AuditEvent
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.preassignment import MANAGER_SCOPE_TEAM_SCOPED
from app.models.rbac import UserPermissionGrant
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
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=employee_client_assignment.id,
            client_manager_id=cm.id,
            source_key=f"bamboo:{key}:{employee_client_assignment.id}",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.commit()
    return cm


def _bamboo_pa(seeded, *, email: str):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp = seeded["employees"]["a1"]
    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=emp.id, client_id=client_a.id).one()
    _link_bamboo_manager(db, client=client_a, email_normalized=email, employee_client_assignment=eca, key=email)
    pa = _team_scoped_preassignment(
        db, email=email, client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.commit()
    return pa, emp


def _grant(db, user, key: str):
    db.add(UserPermissionGrant(user_id=user.id, permission_key=key, reason="test"))
    db.commit()


# --------------------------------------------------------------------------- #
# Permission matrix                                                          #
# --------------------------------------------------------------------------- #


def test_no_relevant_permission_is_403_on_all_three_routes(client_factory, seeded):
    pa, emp = _bamboo_pa(seeded, email="perm.none@example.com")
    c = client_factory("no_relationship")
    assert c.get(f"/api/v1/admin/preassignments/{pa.id}/effective-team").status_code == 403
    assert (
        c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id)}).status_code == 403
    )
    assert (
        c.post(f"/api/v1/admin/preassignments/{pa.id}/restore", json={"employee_id": str(emp.id)}).status_code
        == 403
    )


def test_unauthenticated_is_401_or_403(client_factory, seeded):
    pa, _emp = _bamboo_pa(seeded, email="perm.anon@example.com")
    c = client_factory(None)
    assert c.get(f"/api/v1/admin/preassignments/{pa.id}/effective-team").status_code in (401, 403)


def test_new_granular_manage_exclusions_key_can_hide_and_restore(client_factory, seeded):
    db = seeded["db"]
    pa, emp = _bamboo_pa(seeded, email="perm.granular@example.com")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    c = client_factory("no_relationship")

    r = c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id)})
    assert r.status_code == 201, r.text
    r2 = c.post(f"/api/v1/admin/preassignments/{pa.id}/restore", json={"employee_id": str(emp.id)})
    assert r2.status_code == 200, r2.text


def test_granular_view_only_key_can_read_but_not_mutate(client_factory, seeded):
    db = seeded["db"]
    pa, emp = _bamboo_pa(seeded, email="perm.viewonly@example.com")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.view")
    c = client_factory("no_relationship")

    assert c.get(f"/api/v1/admin/preassignments/{pa.id}/effective-team").status_code == 200
    assert (
        c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id)}).status_code == 403
    )


def test_legacy_team_assignments_manage_still_works(client_factory, seeded):
    """Legacy keys keep accepting indefinitely (OR-pattern, no forced sunset)."""
    db = seeded["db"]
    pa, emp = _bamboo_pa(seeded, email="perm.legacy@example.com")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage")
    c = client_factory("no_relationship")

    assert c.get(f"/api/v1/admin/preassignments/{pa.id}/effective-team").status_code == 200
    r = c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id)})
    assert r.status_code == 201, r.text


# --------------------------------------------------------------------------- #
# Validation / idempotency                                                   #
# --------------------------------------------------------------------------- #


def test_unknown_preassignment_id_is_404(client_factory, seeded):
    import uuid

    db = seeded["db"]
    # GET .../effective-team requires view/manage (team_assignments.view,
    # .manage or access.manage) - manage_exclusions alone is NOT an
    # accepted alternative on that route (approved plan's endpoint
    # matrix). Grant both so this test actually reaches the 404-for-
    # unknown-id behaviour on both calls below, rather than failing
    # earlier on a (correct) 403 for the GET.
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.view")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    c = client_factory("no_relationship")
    bogus = str(uuid.uuid4())
    assert c.get(f"/api/v1/admin/preassignments/{bogus}/effective-team").status_code == 404
    assert c.post(f"/api/v1/admin/preassignments/{bogus}/hide", json={"employee_id": bogus}).status_code == 404


def test_hide_non_bamboo_derived_employee_is_400(client_factory, seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp_a2 = seeded["employees"]["a2"]  # no bamboo junction set up for this email
    pa = _team_scoped_preassignment(
        db, email="perm.notbamboo@example.com", client_id=client_a.id, manager_scope=MANAGER_SCOPE_TEAM_SCOPED
    )
    db.commit()
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    c = client_factory("no_relationship")
    r = c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp_a2.id)})
    assert r.status_code == 400


def test_hide_on_client_wide_preassignment_is_400(client_factory, seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    emp = seeded["employees"]["a1"]
    pa = _team_scoped_preassignment(
        db, email="perm.widenotscoped@example.com", client_id=client_a.id, manager_scope="CLIENT_WIDE"
    )
    db.commit()
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    c = client_factory("no_relationship")
    r = c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id)})
    assert r.status_code == 400


def test_restore_unknown_pair_is_404(client_factory, seeded):
    """Restoring a (preassignment, employee) pair with no exclusion row at
    all - never hidden in the first place - is a 404, not a silent no-op
    success. A known preassignment but an employee who was never hidden is
    exactly the "no row exists at all" case the endpoint's own docstring
    describes."""
    db = seeded["db"]
    pa, emp = _bamboo_pa(seeded, email="perm.restore404@example.com")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    c = client_factory("no_relationship")

    r = c.post(f"/api/v1/admin/preassignments/{pa.id}/restore", json={"employee_id": str(emp.id)})
    assert r.status_code == 404, r.text


# --------------------------------------------------------------------------- #
# Audit events                                                               #
# --------------------------------------------------------------------------- #


def test_hide_and_restore_record_the_expected_audit_events(client_factory, seeded):
    db = seeded["db"]
    pa, emp = _bamboo_pa(seeded, email="audit.hide@example.com")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    c = client_factory("no_relationship")

    r = c.post(
        f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id), "reason": "testing"}
    )
    assert r.status_code == 201, r.text
    hide_audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "preassignment_team_exclusion.hide")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    assert hide_audit is not None
    assert hide_audit.details["portal_preassignment_id"] == str(pa.id)
    assert hide_audit.details["employee_id"] == str(emp.id)
    assert hide_audit.details["previous_state"] == "visible"
    assert hide_audit.details["resulting_state"] == "hidden"
    assert hide_audit.details["reason"] == "testing"

    r2 = c.post(f"/api/v1/admin/preassignments/{pa.id}/restore", json={"employee_id": str(emp.id)})
    assert r2.status_code == 200, r2.text
    restore_audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "preassignment_team_exclusion.restore")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    assert restore_audit is not None
    assert restore_audit.details["previous_state"] == "hidden"
    assert restore_audit.details["resulting_state"] == "visible"


def test_scope_change_via_team_patch_invalidation_is_audited(client_factory, seeded):
    db = seeded["db"]
    seeded["clients"]["a"]
    pa, emp = _bamboo_pa(seeded, email="audit.invalidate@example.com")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_exclusions")
    _grant(db, seeded["users"]["no_relationship"], "team_assignments.manage_assignments")
    c = client_factory("no_relationship")

    r = c.post(f"/api/v1/admin/preassignments/{pa.id}/hide", json={"employee_id": str(emp.id)})
    assert r.status_code == 201, r.text

    r2 = c.patch(
        f"/api/v1/admin/preassignments/{pa.id}/team",
        json={"manager_scope": "CLIENT_WIDE", "employee_ids": []},
    )
    assert r2.status_code == 200, r2.text

    invalidation_audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "preassignment_team_exclusion.invalidated_by_scope_change")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    assert invalidation_audit is not None
    assert invalidation_audit.details["employee_id"] == str(emp.id)
    assert invalidation_audit.details["trigger"] == "scope_changed_to_client_wide"
