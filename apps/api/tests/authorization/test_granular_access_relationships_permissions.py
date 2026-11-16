"""
Tests for the v2.5.0 granular Access & Relationships + Preassignments split:
access.manage is replaced, on each affected endpoint, by a narrower pair
(access_users.{view,manage}, access_relationships.{view,manage},
access_effective.{view,manage}) plus a fully independent
preassignments.{view,manage} pair - while access.manage itself keeps working
as a backward-compatible alternative on every one of them.

UserPermissionGrant has no FK to `permissions` (see its own docstring), so
these tests grant permissions directly via the ORM without needing
seed_rbac_catalogue - mirrors the pattern already used in
test_preassignment_client_permissions.py for team_assignments.manage.
"""
import pytest

from app.models.rbac import UserPermissionGrant


def _grant(seeded, user_key: str, *permission_keys: str) -> None:
    db = seeded["db"]
    user = seeded["users"][user_key]
    for key in permission_keys:
        db.add(UserPermissionGrant(user_id=user.id, permission_key=key, reason="test"))
    db.commit()


@pytest.fixture()
def relationships_only(seeded):
    _grant(seeded, "no_relationship", "access_relationships.view", "access_relationships.manage")
    return "no_relationship"


@pytest.fixture()
def preassignments_only(seeded):
    _grant(seeded, "no_relationship", "preassignments.view", "preassignments.manage")
    return "no_relationship"


@pytest.fixture()
def users_view_only(seeded):
    _grant(seeded, "no_relationship", "access_users.view")
    return "no_relationship"


@pytest.fixture()
def users_manage_only(seeded):
    _grant(seeded, "no_relationship", "access_users.manage")
    return "no_relationship"


@pytest.fixture()
def effective_manage_only(seeded):
    """
    Granted directly via ORM (bypassing the API's own rejection - see
    test_access_effective_manage_is_not_directly_grantable_via_api below)
    to prove the endpoint-level guard (_require_actor_is_portal_administrator)
    is what actually stops mutation, not merely the grant-eligibility check.
    """
    _grant(seeded, "no_relationship", "access_effective.manage")
    return "no_relationship"


# --------------------------------------------------------------------------- #
# Relationships                                                               #
# --------------------------------------------------------------------------- #


def test_relationships_only_can_list_grant_revoke(client_factory, seeded, relationships_only):
    c = client_factory(relationships_only)
    client_a = seeded["clients"]["a"]
    target_user = seeded["users"]["client_user_a"]

    listed = c.get("/api/v1/admin/relationships")
    assert listed.status_code == 200

    created = c.post(
        "/api/v1/admin/user-client-assignments",
        json={"user_id": str(target_user.id), "client_id": str(client_a.id), "assignment_type": "DIJI_CS"},
    )
    assert created.status_code == 201, created.text
    assignment_id = created.json()["id"]

    revoked = c.patch(f"/api/v1/admin/user-client-assignments/{assignment_id}", json={"status": "REVOKED"})
    assert revoked.status_code == 200


def test_relationships_only_403_on_users_effective_access_and_preassignments(
    client_factory, relationships_only
):
    c = client_factory(relationships_only)
    assert c.get("/api/v1/admin/users").status_code == 403
    assert c.get("/api/v1/admin/users/00000000-0000-0000-0000-000000000000/effective-access").status_code == 403
    assert c.get("/api/v1/admin/preassignments").status_code == 403
    assert (
        c.post(
            "/api/v1/admin/preassignments", json={"email": "x@example.com", "intended_role": "DIJI_CS"}
        ).status_code
        == 403
    )


def test_relationships_only_can_reach_lookup_pickers(client_factory, relationships_only):
    c = client_factory(relationships_only)
    assert c.get("/api/v1/admin/clients/lookup").status_code == 200
    assert c.get("/api/v1/admin/users/lookup").status_code == 200
    # Effective Access catalogue-consistency fix: the full admin-fields
    # client list is the same Relationships-area data access_relationships.*
    # already governs elsewhere (list_relationships, user-client-assignment
    # mutations) - it must not be access.manage-only.
    assert c.get("/api/v1/admin/clients").status_code == 200


def test_team_assignments_manage_only_can_list_relationships(client_factory, seeded):
    """
    v2.7.0.1 fix: GET /admin/relationships must also accept
    team_assignments.manage alone (mirroring the already-established
    /admin/clients/lookup precedent) so a Team-Assignments-only
    administrator (no access.manage / access_relationships.*) can see
    which TEAM_SCOPED Client Manager relationships exist - otherwise the
    Team Assignments manager/client dropdown would silently stay empty
    for that persona even with real eligible relationships in the
    database. This permission alone must still 403 on the full admin
    user/client registers and on preassignments, exactly like
    relationships_only above - it is additive, not a backdoor into
    anything else.
    """
    _grant(seeded, "no_relationship", "team_assignments.manage")
    c = client_factory("no_relationship")

    listed = c.get("/api/v1/admin/relationships")
    assert listed.status_code == 200

    assert c.get("/api/v1/admin/users").status_code == 403
    assert c.get("/api/v1/admin/clients").status_code == 403


# --------------------------------------------------------------------------- #
# Preassignments - fully independent, never implied by Relationships          #
# --------------------------------------------------------------------------- #


def test_preassignments_only_full_crud_and_lookup(client_factory, seeded, preassignments_only):
    c = client_factory(preassignments_only)
    client_a = seeded["clients"]["a"]

    assert c.get("/api/v1/admin/clients/lookup").status_code == 200

    created = c.post(
        "/api/v1/admin/preassignments",
        json={"email": "new.hire@example.com", "intended_role": "CLIENT_USER", "client_id_hint": str(client_a.id)},
    )
    assert created.status_code == 201, created.text
    preassignment_id = created.json()["id"]

    listed = c.get("/api/v1/admin/preassignments")
    assert listed.status_code == 200

    approved = c.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": "APPROVED"})
    assert approved.status_code == 200


def test_preassignments_only_403_on_relationships(client_factory, seeded, preassignments_only):
    c = client_factory(preassignments_only)
    client_a = seeded["clients"]["a"]
    target_user = seeded["users"]["client_user_a"]
    assert c.get("/api/v1/admin/relationships").status_code == 403
    assert (
        c.post(
            "/api/v1/admin/user-client-assignments",
            json={"user_id": str(target_user.id), "client_id": str(client_a.id), "assignment_type": "DIJI_CS"},
        ).status_code
        == 403
    )


def test_relationships_manage_alone_cannot_reach_preassignments(client_factory, relationships_only):
    """Proves the split is not accidentally bridged: access_relationships.manage
    must never satisfy the preassignments gate."""
    c = client_factory(relationships_only)
    assert c.get("/api/v1/admin/preassignments").status_code == 403


# --------------------------------------------------------------------------- #
# Users                                                                       #
# --------------------------------------------------------------------------- #


def test_users_view_only_can_list_but_not_mutate(client_factory, seeded, users_view_only):
    c = client_factory(users_view_only)
    target = seeded["users"]["client_user_a"]
    assert c.get("/api/v1/admin/users").status_code == 200
    assert c.get(f"/api/v1/admin/users/{target.id}").status_code == 200
    assert c.patch(f"/api/v1/admin/users/{target.id}/active", json={"is_active": False}).status_code == 403
    assert (
        c.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True}).status_code
        == 403
    )


def test_users_manage_only_can_deactivate_but_not_promote_or_edit_roles(
    client_factory, seeded, users_manage_only
):
    """Correction 2: access_users.manage alone is not sufficient to promote a
    Portal Administrator or grant/revoke a role - that still hard-requires the
    actor to hold the portal_administrator role."""
    c = client_factory(users_manage_only)
    target = seeded["users"]["client_user_a"]

    deactivated = c.patch(f"/api/v1/admin/users/{target.id}/active", json={"is_active": False})
    assert deactivated.status_code == 200

    promoted = c.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert promoted.status_code == 403

    role_grant = c.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": "org_wide_viewer"})
    assert role_grant.status_code == 403


# --------------------------------------------------------------------------- #
# Effective Access                                                            #
# --------------------------------------------------------------------------- #


def test_access_effective_manage_is_not_directly_grantable_via_api(client_factory, seeded):
    """Correction 1: an admin cannot grant access_effective.manage to anyone -
    the grant endpoint itself refuses it with a clear message."""
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]
    resp = admin.post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "access_effective.manage", "reason": "testing"},
    )
    assert resp.status_code == 400
    assert "portal-administrator-only" in resp.json()["detail"].lower()


def test_access_effective_view_is_freely_grantable(client_factory, seeded):
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]
    resp = admin.post(
        f"/api/v1/admin/users/{target.id}/permissions",
        json={"permission_key": "access_effective.view", "reason": "testing"},
    )
    assert resp.status_code == 201, resp.text


def test_effective_manage_granted_directly_still_403s_on_mutation(client_factory, effective_manage_only):
    """Even a directly-ORM-granted access_effective.manage (bypassing the API's
    own rejection) cannot actually grant/revoke - _require_actor_is_portal_administrator
    is a separate, unbypassable hard guard keyed on the real role, not the permission."""
    c = client_factory(effective_manage_only)
    resp = c.post(
        "/api/v1/admin/users/00000000-0000-0000-0000-000000000000/permissions",
        json={"permission_key": "access_users.view", "reason": "x"},
    )
    assert resp.status_code == 403


# --------------------------------------------------------------------------- #
# Backward compatibility: access.manage keeps working everywhere              #
# --------------------------------------------------------------------------- #


def test_access_manage_still_works_on_every_regated_endpoint(client_factory, seeded):
    admin = client_factory("admin")
    assert admin.get("/api/v1/admin/users").status_code == 200
    assert admin.get("/api/v1/admin/relationships").status_code == 200
    assert admin.get(f"/api/v1/admin/users/{seeded['users']['client_user_a'].id}/effective-access").status_code == 200
    assert admin.get("/api/v1/admin/preassignments").status_code == 200
    assert admin.get("/api/v1/admin/clients/lookup").status_code == 200
    assert admin.get("/api/v1/admin/users/lookup").status_code == 200


def test_no_permission_at_all_403s_everywhere(client_factory):
    c = client_factory("client_user_a")
    assert c.get("/api/v1/admin/users").status_code == 403
    assert c.get("/api/v1/admin/relationships").status_code == 403
    assert c.get("/api/v1/admin/preassignments").status_code == 403
    assert c.get("/api/v1/admin/users/lookup").status_code == 403
