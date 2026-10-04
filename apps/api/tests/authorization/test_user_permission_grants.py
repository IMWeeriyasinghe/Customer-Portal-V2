"""
Per-user additive entitlements (Phase 5).

Roles stay the source of DEFAULT capability; a direct per-user grant
(user_permission_grants) only ever ADDS one non-baseline Management capability
to one user. Enforcement flows through the single compute_permissions()
resolver, so a grant opens the matching route with no per-route change and a
hidden tab is never the authorization boundary.

Canonical scenario: five Organisation-wide Viewers, exactly one also directly
granted impersonation.use -> only that one gains the capability; the other
four are unchanged.
"""

from datetime import UTC, datetime

import pytest

from app.models.audit import AuditEvent
from app.models.rbac import ROLE_ORG_WIDE_VIEWER, UserRole
from app.repositories.rbac import (
    active_permission_keys_for_user,
    get_role_by_key,
    grant_permission,
    seed_rbac_catalogue,
)
from app.services.permissions import compute_permissions


@pytest.fixture()
def rbac_seeded(seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)

    def _grant_role(user_key: str, role_key: str) -> None:
        role = get_role_by_key(db, role_key)
        db.add(UserRole(user_id=seeded["users"][user_key].id, role_id=role.id, granted_at=datetime.now(UTC)))
        db.commit()

    seeded["grant_role"] = _grant_role
    return seeded


# --------------------------------------------------------------------------- #
# compute_permissions - the single resolver                                   #
# --------------------------------------------------------------------------- #


def test_direct_grant_unions_into_effective_permissions(rbac_seeded, client_factory):
    db = rbac_seeded["db"]
    rbac_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)
    viewer = rbac_seeded["users"]["no_relationship"]

    before = compute_permissions(db, viewer)
    assert "impersonation.use" not in before.permissions
    assert before.direct_permissions == frozenset()

    resp = client_factory("admin").post(
        f"/api/v1/admin/users/{viewer.id}/permissions",
        json={"permission_key": "impersonation.use", "reason": "On-call incident cover for Q4"},
    )
    assert resp.status_code == 201, resp.text

    after = compute_permissions(db, viewer)
    assert "impersonation.use" in after.permissions
    assert after.direct_permissions == frozenset({"impersonation.use"})
    # role-derived set is unchanged - the grant is purely additive
    assert after.role_permissions == before.role_permissions


def test_five_viewers_only_the_granted_one_gains_the_capability(rbac_seeded, client_factory):
    db = rbac_seeded["db"]
    viewer_keys = [
        "client_user_a",
        "manager_wide_a",
        "manager_team_b",
        "diji_cs_ab",
        "no_relationship",
    ]
    for key in viewer_keys:
        rbac_seeded["grant_role"](key, ROLE_ORG_WIDE_VIEWER)

    chosen = rbac_seeded["users"]["no_relationship"]
    resp = client_factory("admin").post(
        f"/api/v1/admin/users/{chosen.id}/permissions",
        json={"permission_key": "impersonation.use", "reason": "Sole delegated operator"},
    )
    assert resp.status_code == 201, resp.text

    for key in viewer_keys:
        user = rbac_seeded["users"][key]
        has_it = "impersonation.use" in compute_permissions(db, user).permissions
        assert has_it is (key == "no_relationship"), key


def test_lone_direct_grant_opens_a_management_route_for_a_plain_user(rbac_seeded, client_factory):
    """A user with no role at all, given only impersonation.use, reaches the
    Management Overview - and its response carries ONLY the impersonation block."""
    plain = rbac_seeded["users"]["no_relationship"]
    assert client_factory("no_relationship").get("/api/v1/admin/overview-summary").status_code == 403

    client_factory("admin").post(
        f"/api/v1/admin/users/{plain.id}/permissions",
        json={"permission_key": "impersonation.use", "reason": "Delegated View-As only"},
    )

    s = client_factory("no_relationship").get("/api/v1/admin/overview-summary")
    assert s.status_code == 200, s.text
    body = s.json()
    assert body["impersonation"] is not None
    assert body["access"] is None
    assert body["sync"] is None
    assert body["audit_recent"] is None
    assert body["content"] is None
    assert body["derived_access"] is None


# --------------------------------------------------------------------------- #
# Guardrails                                                                  #
# --------------------------------------------------------------------------- #


def test_no_self_escalation(rbac_seeded, client_factory):
    admin = rbac_seeded["users"]["admin"]
    resp = client_factory("admin").post(
        f"/api/v1/admin/users/{admin.id}/permissions",
        json={"permission_key": "impersonation.use", "reason": "trying to grant myself"},
    )
    assert resp.status_code == 403
    assert "yourself" in resp.json()["detail"].lower()


def test_non_portal_administrator_cannot_grant_even_with_access_manage(rbac_seeded, client_factory):
    """A user given access.manage *directly* (not the role) still cannot
    grant permissions - the endpoint checks the actor's real role.

    v2.10.0: access.manage moved into the non-grantable set, so a FRESH
    grant through the API (POST /users/{id}/permissions) is now itself
    rejected (400) - that policy has its own dedicated test elsewhere
    (test_legacy_permission_transition.py). This test's actual subject is
    unrelated to grantability - whether an existing direct access.manage
    holder is still blocked by the portal_administrator-role check - so it
    simulates a pre-existing legacy holder via the repository layer
    directly (grant_permission), exactly how such a holder would already
    exist from before this release, rather than through the now-rejecting
    endpoint.
    """
    db = rbac_seeded["db"]
    delegate = rbac_seeded["users"]["client_user_a"]
    grant_permission(
        db,
        user_id=delegate.id,
        permission_key="access.manage",
        granted_by_user_id=None,
        reason="Pre-existing legacy grant",
    )
    db.commit()
    assert "access.manage" in compute_permissions(db, delegate).permissions

    # The delegate can now READ the user list...
    assert client_factory("client_user_a").get("/api/v1/admin/users").status_code == 200
    # ...but cannot grant a permission to anyone (not a Portal Administrator).
    target = rbac_seeded["users"]["no_relationship"]
    blocked = client_factory("client_user_a").post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "sync.view", "reason": "should be blocked"},
    )
    assert blocked.status_code == 403


def test_baseline_and_unknown_keys_are_rejected(rbac_seeded, client_factory):
    target = rbac_seeded["users"]["no_relationship"]
    c = client_factory("admin")
    for bad_key in ("staff.view", "dashboard.view", "totally.bogus"):
        r = c.post(
            f"/api/v1/admin/users/{target.id}/permissions",
            json={"permission_key": bad_key, "reason": "nope"},
        )
        assert r.status_code == 400, (bad_key, r.text)


def test_reason_is_required(rbac_seeded, client_factory):
    target = rbac_seeded["users"]["no_relationship"]
    r = client_factory("admin").post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "sync.view", "reason": "   "},
    )
    assert r.status_code == 422


def test_protected_owner_direct_grant_cannot_be_revoked(rbac_seeded, client_factory, monkeypatch):
    import app.api.v1.admin as admin_mod

    owner = rbac_seeded["users"]["client_user_a"]
    monkeypatch.setattr(admin_mod, "is_protected_identity", lambda u: u.id == owner.id)

    # A direct grant to the protected owner is a harmless no-op capability-wise,
    # but revoke must be refused for clarity.
    r = client_factory("admin").delete(f"/api/v1/admin/users/{owner.id}/permissions/impersonation.use")
    assert r.status_code == 403
    assert "protected" in r.json()["detail"].lower()


def test_revoke_removes_capability_and_is_idempotent(rbac_seeded, client_factory):
    db = rbac_seeded["db"]
    target = rbac_seeded["users"]["no_relationship"]
    c = client_factory("admin")

    c.post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "sync.view", "reason": "temporary sync review"},
    )
    assert "sync.view" in compute_permissions(db, target).permissions

    r1 = c.delete(f"/api/v1/admin/users/{target.id}/permissions/sync.view")
    assert r1.status_code == 200, r1.text
    assert "sync.view" not in compute_permissions(db, target).permissions
    assert active_permission_keys_for_user(db, target.id) == set()

    # idempotent: revoking again is a clean no-op
    r2 = c.delete(f"/api/v1/admin/users/{target.id}/permissions/sync.view")
    assert r2.status_code == 200


# --------------------------------------------------------------------------- #
# effective-access panel + audit                                             #
# --------------------------------------------------------------------------- #


def test_effective_access_shows_roles_inherited_direct_and_union(rbac_seeded, client_factory):
    rbac_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)
    target = rbac_seeded["users"]["no_relationship"]
    c = client_factory("admin")
    c.post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "impersonation.use", "reason": "Escalation cover"},
    )

    body = c.get(f"/api/v1/admin/users/{target.id}/effective-access").json()
    assert body["roles"] == ["org_wide_viewer"]
    assert body["direct_permissions"] == ["impersonation.use"]
    assert "impersonation.use" in body["effective_permissions"]
    assert len(body["direct_grants"]) == 1
    grant = body["direct_grants"][0]
    assert grant["permission_key"] == "impersonation.use"
    assert grant["reason"] == "Escalation cover"
    assert grant["granted_by_label"]
    assert grant["revoked_at"] is None


def test_grant_and_revoke_write_audit_events(rbac_seeded, client_factory):
    db = rbac_seeded["db"]
    admin = rbac_seeded["users"]["admin"]
    target = rbac_seeded["users"]["no_relationship"]
    c = client_factory("admin")

    c.post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "sync.view", "reason": "Investigating a failed run"},
    )
    c.delete(f"/api/v1/admin/users/{target.id}/permissions/sync.view")

    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.action.in_(("permission.granted", "permission.revoked")))
        .order_by(AuditEvent.created_at)
        .all()
    )
    assert [e.action for e in events] == ["permission.granted", "permission.revoked"]
    for e in events:
        assert e.actor_user_id == admin.id
        assert e.target_id == str(target.id)
        assert e.details["permission"] == "sync.view"
    assert events[0].details["reason"] == "Investigating a failed run"


def test_kill_switch_disables_the_layer(rbac_seeded, client_factory, monkeypatch):
    """ENTITLEMENTS_ENABLED=False: the endpoint 409s and any existing grant
    row is ignored by the resolver."""
    from app.core.config import get_settings

    db = rbac_seeded["db"]
    target = rbac_seeded["users"]["no_relationship"]
    c = client_factory("admin")
    c.post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "sync.view", "reason": "temp"},
    )
    assert "sync.view" in compute_permissions(db, target).permissions

    settings = get_settings()
    monkeypatch.setattr(settings, "entitlements_enabled", False)
    try:
        assert "sync.view" not in compute_permissions(db, target).permissions
        blocked = c.post(
            f"/api/v1/admin/users/{target.id}/permissions",
            json={"permission_key": "team_assignments.manage", "reason": "nope"},
        )
        assert blocked.status_code == 409
    finally:
        monkeypatch.setattr(settings, "entitlements_enabled", True)


def test_permission_catalogue_lists_grantable_flags(rbac_seeded, client_factory):
    body = client_factory("admin").get("/api/v1/admin/permission-catalogue").json()
    by_key = {p["key"]: p for p in body["permissions"]}
    assert by_key["impersonation.use"]["directly_grantable"] is True
    assert by_key["staff.view"]["directly_grantable"] is False
    assert "portal_operations_manager" in by_key["sync.view"]["granted_by_roles"]
    assert body["roles"]["portal_administrator"] == "Portal Administrator"
