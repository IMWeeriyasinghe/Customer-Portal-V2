"""GET /api/v1/me additive `roles` / `permissions` fields (architecture plan)."""
from datetime import UTC, datetime

import pytest

from app.models.rbac import (
    ADMINISTRATOR_PERMISSIONS,
    BASELINE_PERMISSIONS,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_CONTENT_EDITOR,
    UserRole,
)
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue


@pytest.fixture()
def rbac_seeded(seeded):
    seed_rbac_catalogue(seeded["db"])
    return seeded


def test_me_for_a_no_relationship_user_has_baseline_permissions_and_no_roles(rbac_seeded, client_factory):
    client = client_factory("no_relationship")
    resp = client.get("/api/v1/me")
    assert resp.status_code == 200
    body = resp.json()
    assert body["roles"] == []
    assert set(body["permissions"]) == set(BASELINE_PERMISSIONS)


def test_me_for_the_boolean_admin_reports_the_administrator_role_and_every_permission(rbac_seeded, client_factory):
    client = client_factory("admin")
    resp = client.get("/api/v1/me")
    assert resp.status_code == 200
    body = resp.json()
    assert body["roles"] == [ROLE_PORTAL_ADMINISTRATOR]
    assert set(body["permissions"]) == set(ADMINISTRATOR_PERMISSIONS)  # v2.28.0: not the Super-only keys


def test_me_reflects_an_explicit_role_grant(rbac_seeded, client_factory):
    db = rbac_seeded["db"]
    user = rbac_seeded["users"]["no_relationship"]
    role = get_role_by_key(db, ROLE_PORTAL_CONTENT_EDITOR)
    db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
    db.commit()

    client = client_factory("no_relationship")
    resp = client.get("/api/v1/me")
    body = resp.json()

    assert body["roles"] == [ROLE_PORTAL_CONTENT_EDITOR]
    assert set(body["permissions"]) == set(BASELINE_PERMISSIONS) | {
        "dashboard_content.view",
        "dashboard_content.manage",
    }


def test_me_roles_and_permissions_are_sorted_lists(rbac_seeded, client_factory):
    client = client_factory("admin")
    body = client.get("/api/v1/me").json()
    assert body["permissions"] == sorted(body["permissions"])
    assert body["roles"] == sorted(body["roles"])
