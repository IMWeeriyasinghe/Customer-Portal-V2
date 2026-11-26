"""
GET /admin/overview-summary - permission-scoped Management Overview.

Every optional block must be present ONLY for the permission it requires:
a Content Editor's response has no access/sync/audit_recent data at all
(the endpoint is the authorization boundary, not a hidden widget), and a
user with no Management permission gets 403.
"""
from datetime import UTC, datetime

import pytest

from app.models.rbac import (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_CONTENT_EDITOR,
    ROLE_PORTAL_OPERATIONS_MANAGER,
    UserRole,
)
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue


@pytest.fixture()
def rbac_seeded(seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)

    def _grant(user_key: str, role_key: str) -> None:
        role = get_role_by_key(db, role_key)
        db.add(
            UserRole(user_id=seeded["users"][user_key].id, role_id=role.id, granted_at=datetime.now(UTC))
        )
        db.commit()

    seeded["grant_role"] = _grant
    return seeded


def test_portal_admin_gets_every_block(rbac_seeded, client_factory):
    body = client_factory("admin").get("/api/v1/admin/overview-summary")
    assert body.status_code == 200
    s = body.json()
    assert s["status"]["environment"]
    assert s["access"] is not None
    assert s["sync"] is not None
    assert s["derived_access"] is not None
    assert s["audit_recent"] is not None
    assert s["content"] is not None
    assert s["impersonation"] is not None
    assert set(s["access"]["relationships_by_role"]) == {
        "client_user", "client_manager_wide", "client_manager_team", "diji_cs", "business_partner",
    }


def test_content_editor_sees_only_content_block(rbac_seeded, client_factory):
    rbac_seeded["grant_role"]("no_relationship", ROLE_PORTAL_CONTENT_EDITOR)
    s = client_factory("no_relationship").get("/api/v1/admin/overview-summary").json()

    assert s["content"] is not None
    # Nothing outside the content editor's remit - not even as an empty object.
    assert s["access"] is None
    assert s["sync"] is None
    assert s["derived_access"] is None
    assert s["audit_recent"] is None
    assert s["impersonation"] is None
    # status is always present (any Management permission)
    assert s["status"]["version"]


def test_operations_manager_sees_sync_and_audit_not_access(rbac_seeded, client_factory):
    rbac_seeded["grant_role"]("no_relationship", ROLE_PORTAL_OPERATIONS_MANAGER)
    s = client_factory("no_relationship").get("/api/v1/admin/overview-summary").json()

    assert s["sync"] is not None
    assert s["derived_access"] is not None
    assert s["audit_recent"] is not None  # holds operational_audit.view
    assert s["access"] is None
    assert s["content"] is None
    assert s["impersonation"] is None


def test_org_wide_viewer_has_no_management_permission_403(rbac_seeded, client_factory):
    rbac_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)
    r = client_factory("no_relationship").get("/api/v1/admin/overview-summary")
    assert r.status_code == 403


def test_plain_user_403(rbac_seeded, client_factory):
    r = client_factory("client_user_a").get("/api/v1/admin/overview-summary")
    assert r.status_code == 403


def test_unauthenticated_401(rbac_seeded, client_factory):
    r = client_factory(None).get("/api/v1/admin/overview-summary")
    assert r.status_code == 401


def test_content_editor_response_cannot_be_coerced_to_leak_access(rbac_seeded, client_factory):
    """A crafted query string never adds a block the caller lacks the permission for."""
    rbac_seeded["grant_role"]("no_relationship", ROLE_PORTAL_CONTENT_EDITOR)
    s = (
        client_factory("no_relationship")
        .get("/api/v1/admin/overview-summary?include=access,sync,audit_recent&access=1")
        .json()
    )
    assert s["access"] is None
    assert s["sync"] is None
    assert s["audit_recent"] is None


def test_summary_is_served_from_a_short_ttl_cache_and_fresh_bypasses_it(rbac_seeded, client_factory, monkeypatch):
    """
    Phase 1: /admin/overview-summary is memoised process-locally for a few
    seconds (same effective permission set + View-As target). ?fresh=1 - which
    the Management console sends on its post-mutation refresh - bypasses and
    repopulates it.
    """
    import app.api.v1.admin as admin_mod

    admin_mod._OVERVIEW_SUMMARY_CACHE.clear()
    calls = {"n": 0}
    real_access = admin_mod._overview_access

    def _counting_access(db):
        calls["n"] += 1
        return real_access(db)

    monkeypatch.setattr(admin_mod, "_overview_access", _counting_access)
    admin = client_factory("admin")

    assert admin.get("/api/v1/admin/overview-summary").status_code == 200
    assert admin.get("/api/v1/admin/overview-summary").status_code == 200
    assert calls["n"] == 1  # second request served from cache

    assert admin.get("/api/v1/admin/overview-summary?fresh=1").status_code == 200
    assert calls["n"] == 2  # fresh=1 bypassed and recomputed

    admin_mod._OVERVIEW_SUMMARY_CACHE.clear()
