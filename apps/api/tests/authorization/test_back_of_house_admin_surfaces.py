"""
v2.28.0 CP-02 remediation (R1) - Back of House exclusion on the remaining
administrator surfaces, plus the Portal Super Administrator RBAC guards.

Every assertion is made through a direct API call (TestClient), never the
UI. Seed (see test_back_of_house_exclusion.boh): a1 "Nadia Silva" is Back
of House, b1 "Chamari Fernando" has a NULL department (hidden, fail-closed).
"""
import json
from datetime import UTC, datetime

import pytest

from app.api.deps import VIEW_AS_SESSION_HEADER
from app.models.audit import AuditEvent
from app.models.derived_access import DerivedAccessGrant
from app.models.preassignment import PortalPreassignment, PortalPreassignmentEmployeeAssignment
from app.models.rbac import (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    SUPER_ADMIN_ONLY_PERMISSIONS,
    UserRole,
)
from app.repositories.rbac import count_other_active_full_admins, get_role_by_key
from app.services.audit import record_audit_event
from tests.authorization.test_back_of_house_exclusion import _set_flag, boh  # noqa: F401

NOW = datetime(2026, 12, 1, tzinfo=UTC)
A1_NAME = "Nadia Silva"
B1_NAME = "Chamari Fernando"


def _hidden_strings(seeded) -> list[str]:
    return [str(seeded["employees"]["a1"].id), str(seeded["employees"]["b1"].id), A1_NAME, B1_NAME]


def _assert_no_boh(resp) -> None:
    assert resp.status_code == 200, resp.text
    for needle in _hidden_strings(_SEEDED):
        assert needle not in resp.text, needle


def _assert_has_boh(resp, *needles) -> None:
    assert resp.status_code == 200, resp.text
    for needle in needles:
        assert needle in resp.text, needle


@pytest.fixture()
def surfaces(boh):  # noqa: F811
    """boh + rows that reference the hidden employees on every admin surface."""
    global _SEEDED
    _SEEDED = boh
    db = boh["db"]
    a1, b1, a2 = (boh["employees"][k] for k in ("a1", "b1", "a2"))
    bp_user = boh["users"]["diji_bp"]
    for emp in (a1, a2):
        db.add(
            DerivedAccessGrant(
                user_id=bp_user.id, entra_object_id=bp_user.entra_object_id, kind="BUSINESS_PARTNER",
                employee_id=emp.id, status="ACTIVE", source="REPORTS_TO",
                source_key=f"derived:bp:{bp_user.id}:{emp.id}", first_derived_at=NOW, last_verified_at=NOW,
            )
        )
    pre = PortalPreassignment(
        email="pending.cm@example.com", email_normalized="pending.cm@example.com", intended_role="CLIENT_MANAGER",
        client_id_hint=str(boh["clients"]["a"].id), manager_scope="TEAM_SCOPED",
    )
    db.add(pre)
    db.flush()
    for emp in (a1, a2):
        db.add(PortalPreassignmentEmployeeAssignment(portal_preassignment_id=pre.id, employee_id=emp.id))
    db.commit()
    record_audit_event(
        db, actor_user_id=boh["users"]["super"].id, action="employee.inspected", correlation_id=str(a1.id),
        target_type="employee", target_id=str(a1.id),
        details={"employee_id": str(a1.id), "employee_name": A1_NAME},
    )
    record_audit_event(
        db, actor_user_id=boh["users"]["super"].id, action="preassignment.team_updated", correlation_id="x",
        target_type="portal_preassignment", target_id=str(pre.id),
        details={"added_employee_ids": [str(b1.id), str(a2.id)]},
    )
    boh["preassignment"] = pre
    return boh


_SEEDED = None


# --------------------------------------------------------------------------- #
# Access Lookup                                                               #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("email", ["bp.manager@example.com", "cm.detail.a@example.com", "mgr.team.b@example.com"])
def test_access_lookup_detail_hides_back_of_house(surfaces, client_factory, email):
    for actor in ("admin", "role_admin"):
        resp = client_factory(actor).get(f"/api/v1/admin/access-lookup/{email}")
        if email == "bp.manager@example.com":
            # Business Partner of ONLY a hidden employee: nothing left to show -> 404.
            assert resp.status_code == 404
            continue
        _assert_no_boh(resp)


def test_access_lookup_super_and_flag_off_still_show_names(surfaces, client_factory, monkeypatch):
    _assert_has_boh(client_factory("super").get("/api/v1/admin/access-lookup/bp.manager@example.com"), A1_NAME)
    _set_flag(monkeypatch, "false")
    _assert_has_boh(client_factory("admin").get("/api/v1/admin/access-lookup/bp.manager@example.com"), A1_NAME)


# --------------------------------------------------------------------------- #
# Derived grants, pre-assignments, team assignments                            #
# --------------------------------------------------------------------------- #
def test_derived_grants_hide_back_of_house(surfaces, client_factory, monkeypatch):
    bp_id = surfaces["users"]["diji_bp"].id
    a1, a2 = str(surfaces["employees"]["a1"].id), str(surfaces["employees"]["a2"].id)
    for path in ("/api/v1/admin/derived-access-grants", f"/api/v1/admin/users/{bp_id}"):
        resp = client_factory("admin").get(path)
        _assert_no_boh(resp)
        assert a2 in resp.text
        _assert_has_boh(client_factory("super").get(path), a1)
    _set_flag(monkeypatch, "false")
    _assert_has_boh(client_factory("admin").get("/api/v1/admin/derived-access-grants"), a1)


def test_preassignment_lists_hide_back_of_house_members(surfaces, client_factory):
    a2 = str(surfaces["employees"]["a2"].id)
    for params in ({}, {"page": 1, "page_size": 50}):
        resp = client_factory("admin").get("/api/v1/admin/preassignments", params=params)
        _assert_no_boh(resp)
        assert a2 in resp.text
        _assert_has_boh(
            client_factory("super").get("/api/v1/admin/preassignments", params=params),
            str(surfaces["employees"]["a1"].id),
        )


def test_manager_employee_assignment_roster_and_mutations_hide_back_of_house(surfaces, client_factory):
    _assert_no_boh(client_factory("admin").get("/api/v1/admin/manager-employee-assignments"))
    _assert_has_boh(client_factory("super").get("/api/v1/admin/manager-employee-assignments"), B1_NAME)
    db = surfaces["db"]
    from app.models.assignment import UserClientAssignment

    uca = db.query(UserClientAssignment).filter_by(user_id=surfaces["users"]["manager_team_b"].id).first()
    b1 = str(surfaces["employees"]["b1"].id)
    admin = client_factory("admin")
    resp = admin.post(
        "/api/v1/admin/manager-employee-assignments",
        json={"user_client_assignment_id": str(uca.id), "employee_id": b1},
    )
    assert resp.status_code == 404
    resp = admin.post(
        f"/api/v1/admin/manager-employee-assignments/{uca.id}/hide", json={"employee_id": b1}
    )
    assert resp.status_code == 404, resp.text


# --------------------------------------------------------------------------- #
# Audit history (presentation-only redaction; stored rows untouched)          #
# --------------------------------------------------------------------------- #
def test_audit_history_redacts_back_of_house_for_ordinary_admins(surfaces, client_factory):
    db = surfaces["db"]
    before = [(r.target_id, json.dumps(r.details, sort_keys=True)) for r in db.query(AuditEvent).all()]
    admin = client_factory("admin")
    events = admin.get("/api/v1/admin/audit-events")
    _assert_no_boh(events)
    assert "Restricted employee" in events.text
    _assert_no_boh(admin.get("/api/v1/admin/audit-timeline"))
    overview = admin.get("/api/v1/admin/overview-summary", params={"fresh": 1})
    _assert_no_boh(overview)
    # stored rows unchanged
    after = [(r.target_id, json.dumps(r.details, sort_keys=True)) for r in db.query(AuditEvent).all()]
    assert before == after
    sup = client_factory("super")
    _assert_has_boh(sup.get("/api/v1/admin/audit-events"), A1_NAME, str(surfaces["employees"]["b1"].id))
    _assert_has_boh(sup.get("/api/v1/admin/audit-timeline"), A1_NAME)


def test_audit_history_unchanged_when_flag_off(surfaces, client_factory, monkeypatch):
    _set_flag(monkeypatch, "false")
    resp = client_factory("admin").get("/api/v1/admin/audit-events")
    _assert_has_boh(resp, A1_NAME, str(surfaces["employees"]["a1"].id))
    assert "Restricted employee" not in resp.text


# --------------------------------------------------------------------------- #
# Non-admin personas: no admin surface, no Back of House staff data            #
# --------------------------------------------------------------------------- #
def _grant(db, user, role_key):
    db.add(UserRole(user_id=user.id, role_id=get_role_by_key(db, role_key).id, granted_at=NOW))
    db.commit()


@pytest.mark.parametrize("persona", ["diji_cs_ab", "client_user_a", "no_relationship"])
def test_non_admin_personas_get_no_back_of_house(surfaces, client_factory, persona):
    if persona == "no_relationship":
        _grant(surfaces["db"], surfaces["users"][persona], ROLE_ORG_WIDE_VIEWER)
    c = client_factory(persona)
    for path in (
        "/api/v1/admin/access-lookup/bp.manager@example.com",
        "/api/v1/admin/derived-access-grants",
        "/api/v1/admin/preassignments",
        "/api/v1/admin/audit-events",
    ):
        assert c.get(path).status_code == 403, path
    staff = c.get("/api/v1/staff")
    _assert_no_boh(staff)
    a1 = surfaces["employees"]["a1"].id
    assert c.get(f"/api/v1/staff/{a1}/photo").status_code == 404
    assert c.get(f"/api/v1/staff/{a1}").status_code == 404


# --------------------------------------------------------------------------- #
# RBAC: last full administrator / Super Administrator guards                   #
# --------------------------------------------------------------------------- #
def test_super_role_counts_as_full_admin(surfaces):
    db = surfaces["db"]
    users = surfaces["users"]
    users["admin"].is_active = False
    db.query(UserRole).filter_by(user_id=users["role_admin"].id).delete()
    db.commit()
    assert count_other_active_full_admins(db, exclude_user_id=users["role_admin"].id) == 1  # the super admin
    assert count_other_active_full_admins(db, exclude_user_id=users["super"].id) == 0


def test_super_admin_can_remove_the_last_ordinary_admin_role(surfaces, client_factory):
    db = surfaces["db"]
    users = surfaces["users"]
    users["admin"].is_active = False
    db.commit()
    resp = client_factory("super").delete(
        f"/api/v1/admin/users/{users['role_admin'].id}/roles/{ROLE_PORTAL_ADMINISTRATOR}"
    )
    assert resp.status_code == 200, resp.text


def test_last_eligible_admin_cannot_drop_super_role(surfaces, client_factory):
    db = surfaces["db"]
    users = surfaces["users"]
    users["admin"].is_active = False
    db.query(UserRole).filter_by(user_id=users["role_admin"].id).delete()
    db.commit()
    resp = client_factory("super").delete(
        f"/api/v1/admin/users/{users['super'].id}/roles/{ROLE_PORTAL_SUPER_ADMINISTRATOR}"
    )
    assert resp.status_code == 409, resp.text


def test_protected_owner_cannot_lose_super_role(surfaces, client_factory):
    db = surfaces["db"]
    owner = surfaces["users"]["role_admin"]
    owner.is_protected = True
    _grant(db, owner, ROLE_PORTAL_SUPER_ADMINISTRATOR)
    resp = client_factory("super").delete(
        f"/api/v1/admin/users/{owner.id}/roles/{ROLE_PORTAL_SUPER_ADMINISTRATOR}"
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.parametrize("actor", ["admin", "role_admin"])
def test_ordinary_admin_cannot_escalate_to_super(surfaces, client_factory, actor):
    users = surfaces["users"]
    c = client_factory(actor)
    for target in (users[actor], users["no_relationship"]):
        assert c.post(
            f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_SUPER_ADMINISTRATOR}
        ).status_code == 403
        assert c.put(
            f"/api/v1/admin/users/{target.id}/roles", json={"role_keys": [ROLE_PORTAL_SUPER_ADMINISTRATOR]}
        ).status_code == 403
        for key in SUPER_ADMIN_ONLY_PERMISSIONS:
            resp = c.post(
                f"/api/v1/admin/users/{target.id}/permissions",
                json={"permission_key": key, "reason": "attempted escalation"},
            )
            assert resp.status_code in (400, 403, 422), (key, resp.status_code)
    assert c.patch(f"/api/v1/admin/users/{users['super'].id}/active", json={"is_active": False}).status_code == 403


def test_ordinary_admin_functions_still_work(surfaces, client_factory):
    target = surfaces["users"]["no_relationship"]
    resp = client_factory("role_admin").post(
        f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_ORG_WIDE_VIEWER}
    )
    assert resp.status_code == 201, resp.text
    assert client_factory("role_admin").get("/api/v1/admin/employees").status_code == 200


def test_view_as_stays_read_only(surfaces, client_factory):
    sup = client_factory("super")
    target = surfaces["users"]["client_user_a"]
    started = sup.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target.id), "reason": "R1 verification"}
    )
    assert started.status_code == 201, started.text
    headers = {VIEW_AS_SESSION_HEADER: started.json()["session_key"]}
    other = surfaces["users"]["no_relationship"]
    assert sup.post(
        f"/api/v1/admin/users/{other.id}/roles", json={"role_key": ROLE_ORG_WIDE_VIEWER}, headers=headers
    ).status_code == 403
    assert sup.post(
        f"/api/v1/admin/users/{other.id}/roles",
        json={"role_key": ROLE_PORTAL_SUPER_ADMINISTRATOR},
        headers=headers,
    ).status_code == 403
    # While viewing as a client user, the operator's reads are the target's: no Back of House.
    _assert_no_boh(sup.get("/api/v1/staff", headers=headers))


# --------------------------------------------------------------------------- #
# v2.28.0 closure: identifiers typed by hand are enforced by the backend       #
# --------------------------------------------------------------------------- #
def _bp_key(seeded, emp_key: str) -> str:
    return f"derived:bp:{seeded['users']['diji_bp'].id}:{seeded['employees'][emp_key].id}"


def test_suppression_by_hand_typed_source_key_for_back_of_house_is_not_found(surfaces, client_factory):
    db = surfaces["db"]
    from app.models.derived_access import DerivedAccessSuppression

    admin = client_factory("admin")
    # Existing grant for hidden a1.
    resp = admin.post(
        "/api/v1/admin/derived-access-suppressions", json={"source_key": _bp_key(surfaces, "a1"), "reason": "x"}
    )
    assert resp.status_code == 404, resp.text
    # No grant yet, but the key itself names hidden b1: still refused.
    resp = admin.post(
        "/api/v1/admin/derived-access-suppressions", json={"source_key": _bp_key(surfaces, "b1"), "reason": "x"}
    )
    assert resp.status_code == 404, resp.text
    assert db.query(DerivedAccessSuppression).count() == 0
    grant = db.query(DerivedAccessGrant).filter_by(source_key=_bp_key(surfaces, "a1")).one()
    assert grant.status == "ACTIVE"  # not revoked by the refused call

    # Front of House grant still works for the ordinary admin.
    resp = admin.post(
        "/api/v1/admin/derived-access-suppressions", json={"source_key": _bp_key(surfaces, "a2"), "reason": "x"}
    )
    assert resp.status_code == 201, resp.text


def test_super_admin_can_suppress_and_ordinary_admin_cannot_lift_it(surfaces, client_factory):
    resp = client_factory("super").post(
        "/api/v1/admin/derived-access-suppressions", json={"source_key": _bp_key(surfaces, "a1"), "reason": "x"}
    )
    assert resp.status_code == 201, resp.text
    sid = resp.json()["id"]
    lift = client_factory("admin").patch(
        f"/api/v1/admin/derived-access-suppressions/{sid}", json={"is_active": False}
    )
    assert lift.status_code == 404, lift.text
    detail = client_factory("admin").get(f"/api/v1/admin/users/{surfaces['users']['diji_bp'].id}")
    _assert_no_boh(detail)
    lift = client_factory("super").patch(
        f"/api/v1/admin/derived-access-suppressions/{sid}", json={"is_active": False}
    )
    assert lift.status_code == 200, lift.text


def test_revoking_a_back_of_house_team_assignment_by_id_is_not_found(surfaces, client_factory):
    from app.models.assignment import ManagerEmployeeAssignment

    db = surfaces["db"]
    row = db.query(ManagerEmployeeAssignment).filter_by(employee_id=surfaces["employees"]["b1"].id).first()
    assert row is not None
    before = row.status
    resp = client_factory("admin").patch(
        f"/api/v1/admin/manager-employee-assignments/{row.id}", json={"status": "REVOKED"}
    )
    assert resp.status_code == 404, resp.text
    db.refresh(row)
    assert row.status == before


def test_reconcile_output_omits_back_of_house_keys(surfaces, client_factory):
    uid = surfaces["users"]["diji_bp"].id
    resp = client_factory("admin").post(f"/api/v1/admin/users/{uid}/reconcile-derived-access?dry_run=true")
    _assert_no_boh(resp)


def test_user_account_administration_still_works_for_internal_staff(surfaces, client_factory):
    """Portal user accounts (including Back of House staff who use the portal)
    remain administrable; only employee records are restricted."""
    admin = client_factory("admin")
    users = admin.get("/api/v1/admin/users")
    assert users.status_code == 200
    assert any(u["email"] == "bp@example.com" for u in users.json())
    assert admin.get(f"/api/v1/admin/users/{surfaces['users']['diji_bp'].id}").status_code == 200
