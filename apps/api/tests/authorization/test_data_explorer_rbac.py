"""
Data Explorer stays administrator-only under the new permission model
(confirmed decision) - not delegated to any other role, incl. a role-only
(not boolean) portal_administrator, and NOT reachable by org_wide_viewer
despite its all-clients data breadth.
"""
from datetime import UTC, datetime

from app.models.rbac import ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_ADMINISTRATOR, UserRole
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue

from .test_role_management import _add_user


def _grant(db, user, role_key):
    role = get_role_by_key(db, role_key)
    db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
    db.commit()


def test_role_only_portal_administrator_can_use_data_explorer(client_factory, seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    role_only_admin = _add_user(db, email="role.only.admin@dijitalteam.example")
    _grant(db, role_only_admin, ROLE_PORTAL_ADMINISTRATOR)
    seeded["users"]["role_only_admin"] = role_only_admin

    client = client_factory("role_only_admin")
    resp = client.get("/api/v1/admin/data-explorer/tables")
    assert resp.status_code == 200


def test_org_wide_viewer_cannot_use_data_explorer_despite_all_clients_breadth(client_factory, seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    viewer = _add_user(db, email="org.viewer@dijitalteam.example")
    _grant(db, viewer, ROLE_ORG_WIDE_VIEWER)
    seeded["users"]["org_viewer"] = viewer

    client = client_factory("org_viewer")
    resp = client.get("/api/v1/admin/data-explorer/tables")
    assert resp.status_code == 403
