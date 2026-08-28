"""
Derived-access effect on compute_scope() and every scoped endpoint.

Uses the shared authorization fixtures (seeded / client_factory). Derived
grants are inserted directly - the reconciliation service has its own
unit tests (tests/test_derived_access_reconcile.py); here we prove the
grants land in scope correctly and flow through /me, /staff, /leave and
the photo proxy, and that admin derived-access endpoints are admin-only.
"""
from datetime import UTC, datetime

import pytest

from app.models.derived_access import (
    DERIVED_MANAGER_SCOPE,
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    SOURCE_CLIENT_DETAILS,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
)
from app.models.employee import EmployeeClientAssignment
from app.services.scope import compute_scope

NOW = datetime(2026, 8, 28, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _derived_access_flags_on(monkeypatch):
    """These tests exercise the feature itself - turn the kill switches on."""
    from app.core.config import get_settings

    monkeypatch.setenv("DERIVED_ACCESS_READ_ENABLED", "true")
    monkeypatch.setenv("DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED", "true")
    monkeypatch.setenv("DERIVED_ACCESS_SYNC_RECONCILE_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _bp_grant(db, user, employee):
    db.add(
        DerivedAccessGrant(
            user_id=user.id, entra_object_id=user.entra_object_id or "", kind=KIND_BUSINESS_PARTNER,
            employee_id=employee.id, status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{user.id}:{employee.id}", first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db.commit()


def _cm_grant(db, user, client):
    db.add(
        DerivedAccessGrant(
            user_id=user.id, entra_object_id=user.entra_object_id or "", kind=KIND_CLIENT_MANAGER,
            client_id=client.id, manager_scope=DERIVED_MANAGER_SCOPE, status=GRANT_ACTIVE,
            source=SOURCE_CLIENT_DETAILS, source_key=f"derived:cm:{user.id}:{client.id}",
            first_derived_at=NOW, last_verified_at=NOW,
        )
    )
    db.commit()


# --------------------------------------------------------------------------
# Business Partner
# --------------------------------------------------------------------------


def test_bp_scope_is_the_named_employees_only_never_their_client(seeded):
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]  # belongs to client A
    _bp_grant(db, bp_user, report)

    scope = compute_scope(db, bp_user)

    assert scope.visible_employee_ids == {report.id}
    assert scope.visible_client_ids == set()  # NEVER the employee's client
    assert scope.client_relationships == []  # BP is not a client relationship
    assert scope.derived_business_partner is True


def test_bp_cannot_see_a_reports_co_worker(seeded):
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    coworker = seeded["employees"]["a2"]  # same client A, not managed by bp_user
    _bp_grant(db, bp_user, report)

    scope = compute_scope(db, bp_user)
    assert coworker.id not in scope.visible_employee_ids
    assert scope.can_see_employee(report.id) is True
    assert scope.can_see_employee(coworker.id) is False


def test_bp_with_multiple_reports_sees_all_of_them(seeded):
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    r1, r2 = seeded["employees"]["a1"], seeded["employees"]["b1"]  # different clients
    _bp_grant(db, bp_user, r1)
    _bp_grant(db, bp_user, r2)

    scope = compute_scope(db, bp_user)
    assert scope.visible_employee_ids == {r1.id, r2.id}
    assert scope.visible_client_ids == set()


def test_bp_can_coexist_with_a_direct_diji_cs_role(seeded):
    db = seeded["db"]
    user = seeded["users"]["diji_cs_ab"]  # already DIJI_CS for clients A and B
    report_c = seeded["employees"]["c1"]  # client C - outside the CS scope
    _bp_grant(db, user, report_c)

    scope = compute_scope(db, user)
    # union: CS clients A+B employees, PLUS the single BP-reported employee at C
    assert report_c.id in scope.visible_employee_ids
    assert seeded["clients"]["c"].id not in scope.visible_client_ids  # BP never adds the client
    assert seeded["employees"]["a1"].id in scope.visible_employee_ids  # CS access intact
    assert scope.derived_business_partner is True


def test_bp_staff_detail_hides_the_employees_client_and_second_relationship(seeded, client_factory):
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    # give the report a second, unrelated current client relationship (client C)
    db.add(
        EmployeeClientAssignment(
            employee_id=report.id, client_id=seeded["clients"]["c"].id, source_key="a1-c-extra", status="CURRENT"
        )
    )
    db.commit()
    _bp_grant(db, bp_user, report)

    resp = client_factory("no_relationship").get(f"/api/v1/staff/{report.id}")
    assert resp.status_code == 200
    body = resp.json()
    # the BP sees the person, but no client relationship rows are exposed
    assert body["display_name"] == report.display_name
    assert body.get("client_relationships", []) == []


# --------------------------------------------------------------------------
# Client Manager
# --------------------------------------------------------------------------


def test_derived_cm_is_team_scoped_and_limited_to_junction_linked_current_employees(seeded):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    client_a = seeded["clients"]["a"]
    managed_emp = seeded["employees"]["a1"]
    other_emp = seeded["employees"]["a2"]  # same client, NOT linked to this manager

    # link only a1 to this manager via the BambooHR junction
    from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager

    cm = ClientManager(
        client_id=client_a.id, manager_name="M", manager_email=user.email,
        manager_email_normalized=user.email_normalized, source_key=f"cd:{client_a.id}:{user.email_normalized}",
        is_active=True, first_seen_at=NOW, last_seen_at=NOW, last_synced_at=NOW,
    )
    db.add(cm)
    db.flush()
    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=managed_emp.id, client_id=client_a.id).one()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id, client_manager_id=cm.id,
            source_key=f"{eca.id}:{cm.id}", is_current=True, first_seen_at=NOW, last_seen_at=NOW,
        )
    )
    db.commit()
    _cm_grant(db, user, client_a)

    scope = compute_scope(db, user)
    rels = [r for r in scope.client_relationships if r.client_id == client_a.id]
    assert len(rels) == 1
    assert rels[0].assignment_type == "CLIENT_MANAGER"
    assert rels[0].manager_scope == "TEAM_SCOPED"  # never client-wide
    assert rels[0].source == "DERIVED_BAMBOOHR"
    assert managed_emp.id in scope.visible_employee_ids
    assert other_emp.id not in scope.visible_employee_ids  # no whole-client fallback


def test_derived_cm_with_no_junctions_sees_zero_employees(seeded):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    client_a = seeded["clients"]["a"]
    _cm_grant(db, user, client_a)  # grant exists but no client_managers junction rows

    scope = compute_scope(db, user)
    assert client_a.id in scope.visible_client_ids
    assert scope.visible_employee_ids == set()  # never falls back to the whole client


def test_derived_cm_never_leaks_a_second_client(seeded):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    _cm_grant(db, user, seeded["clients"]["a"])

    scope = compute_scope(db, user)
    assert seeded["clients"]["b"].id not in scope.visible_client_ids
    assert seeded["employees"]["b1"].id not in scope.visible_employee_ids


def test_revoked_derived_grant_contributes_nothing(seeded):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    db.add(
        DerivedAccessGrant(
            user_id=user.id, entra_object_id="x", kind=KIND_BUSINESS_PARTNER, employee_id=report.id,
            status="REVOKED", source=SOURCE_REPORTS_TO, source_key=f"derived:bp:{user.id}:{report.id}",
            first_derived_at=NOW, last_verified_at=NOW, revoked_at=NOW,
        )
    )
    db.commit()
    scope = compute_scope(db, user)
    assert scope.visible_employee_ids == set()
    assert scope.derived_business_partner is False


# --------------------------------------------------------------------------
# /me
# --------------------------------------------------------------------------


def test_me_reports_business_partner_and_derived_source(seeded, client_factory):
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    _bp_grant(db, bp_user, seeded["employees"]["a1"])

    body = client_factory("no_relationship").get("/api/v1/me").json()
    assert body["is_business_partner"] is True
    assert body["client_relationships"] == []
    assert body["visible_employee_count"] == 1

    # a derived CM shows up as a client relationship tagged DERIVED_BAMBOOHR
    _cm_grant(db, bp_user, seeded["clients"]["a"])
    body2 = client_factory("no_relationship").get("/api/v1/me").json()
    cm_rels = [r for r in body2["client_relationships"] if r["source"] == "DERIVED_BAMBOOHR"]
    assert len(cm_rels) == 1
    assert cm_rels[0]["manager_scope"] == "TEAM_SCOPED"


# --------------------------------------------------------------------------
# Scoped endpoints honour derived access
# --------------------------------------------------------------------------


def test_staff_leave_and_photo_endpoints_are_scoped_by_a_bp_grant(seeded, client_factory):
    db = seeded["db"]
    bp_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]      # has leave data + is in-scope
    coworker = seeded["employees"]["a2"]    # out of scope
    _bp_grant(db, bp_user, report)
    c = client_factory("no_relationship")

    # list: exactly the one reported employee
    listing = c.get("/api/v1/staff?limit=500").json()
    assert {row["employee_id"] for row in listing} == {str(report.id)}

    # in-scope detail + leave OK
    assert c.get(f"/api/v1/staff/{report.id}").status_code == 200
    assert c.get(f"/api/v1/staff/{report.id}/leave-balances").status_code == 200
    assert c.get(f"/api/v1/staff/{report.id}/leave-requests").status_code == 200

    # out-of-scope co-worker: 404 everywhere (never 403)
    assert c.get(f"/api/v1/staff/{coworker.id}").status_code == 404
    assert c.get(f"/api/v1/staff/{coworker.id}/leave-balances").status_code == 404
    assert c.get(f"/api/v1/staff/{coworker.id}/photo").status_code == 404
    assert c.get("/api/v1/leave/team-balances").status_code == 200


def test_view_as_applies_the_targets_derived_scope(seeded, client_factory):
    db = seeded["db"]
    target = seeded["users"]["no_relationship"]
    report = seeded["employees"]["b1"]
    _bp_grant(db, target, report)

    admin_client = client_factory("admin")
    start = admin_client.post(
        "/api/v1/admin/view-as", json={"target_user_id": str(target.id), "reason": "support"}
    )
    assert start.status_code == 201
    key = start.json()["session_key"]

    me_as_target = admin_client.get("/api/v1/me", headers={"X-View-As-Session": key}).json()
    assert me_as_target["is_business_partner"] is True
    assert me_as_target["visible_employee_count"] == 1

    staff_as_target = admin_client.get("/api/v1/staff?limit=500", headers={"X-View-As-Session": key}).json()
    assert {row["employee_id"] for row in staff_as_target} == {str(report.id)}


# --------------------------------------------------------------------------
# Admin derived-access endpoints
# --------------------------------------------------------------------------


def test_admin_derived_access_endpoints_reject_non_admin(seeded, client_factory):
    db = seeded["db"]
    target = seeded["users"]["no_relationship"]
    _bp_grant(db, target, seeded["employees"]["a1"])
    c = client_factory("client_user_a")  # a plain client user

    assert c.get("/api/v1/admin/derived-access-grants").status_code == 403
    assert c.post(
        "/api/v1/admin/derived-access-suppressions", json={"source_key": "x", "reason": "y"}
    ).status_code == 403
    assert c.post(f"/api/v1/admin/users/{target.id}/reconcile-derived-access").status_code == 403


def test_admin_can_suppress_a_grant_and_it_removes_effective_access(seeded, client_factory):
    db = seeded["db"]
    target = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    _bp_grant(db, target, report)
    source_key = f"derived:bp:{target.id}:{report.id}"
    admin_client = client_factory("admin")

    resp = admin_client.post(
        "/api/v1/admin/derived-access-suppressions",
        json={"source_key": source_key, "reason": "left the team early"},
    )
    assert resp.status_code == 201
    assert resp.json()["is_active"] is True

    # grant is now revoked -> target sees nothing
    scope = compute_scope(db, db.get(type(target), target.id))
    assert scope.visible_employee_ids == set()

    detail = admin_client.get(f"/api/v1/admin/users/{target.id}").json()
    assert detail["suppressions"][0]["reason"] == "left the team early"
    assert any(g["suppressed"] for g in detail["derived_grants"])
