"""
Persona x endpoint matrix (architecture plan §14) - one representative
GET per permission family, checked against every one of the assignable
roles plus a no-role baseline user. Catches an accidentally-mis-wired
require_permission(...) call anywhere in the PR 3 cutover that the
per-feature test files might not happen to exercise.
"""
from datetime import UTC, datetime

import pytest

from app.models.rbac import (
    FIXED_GRANTABLE_ROLES,
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_CONTENT_EDITOR,
    ROLE_PORTAL_OPERATIONS_MANAGER,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    UserRole,
)
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue

from .test_role_management import _add_user

# endpoint -> permission family it requires
_ENDPOINTS = {
    "/api/v1/admin/users": "access.manage",
    "/api/v1/admin/relationships": "access.manage",
    "/api/v1/admin/announcements": "dashboard_content.view",
    "/api/v1/admin/sync-runs": "sync.view",
    "/api/v1/admin/sync-status": "sync.view",
    "/api/v1/admin/derived-access-grants": "derived_access.view",
    "/api/v1/admin/data-explorer/tables": "data_explorer.view",
    "/api/v1/admin/view-as/active": "impersonation.use",
}

# role -> the permission families it holds (beyond baseline)
_ROLE_GRANTS = {
    ROLE_ORG_WIDE_VIEWER: set(),
    ROLE_PORTAL_CONTENT_EDITOR: {"dashboard_content.view"},
    ROLE_PORTAL_OPERATIONS_MANAGER: {"sync.view", "derived_access.view"},
    ROLE_PORTAL_ADMINISTRATOR: {
        "access.manage",
        "dashboard_content.view",
        "sync.view",
        "derived_access.view",
        "data_explorer.view",
        "impersonation.use",
    },
    # v2.28.0: Super Administrator holds every Administrator family too.
    ROLE_PORTAL_SUPER_ADMINISTRATOR: {
        "access.manage",
        "dashboard_content.view",
        "sync.view",
        "derived_access.view",
        "data_explorer.view",
        "impersonation.use",
    },
    None: set(),  # no role at all - baseline only
}


@pytest.fixture()
def matrix_seeded(seeded):
    seed_rbac_catalogue(seeded["db"])
    return seeded


def _persona_client(matrix_seeded, client_factory, role_key: str | None):
    db = matrix_seeded["db"]
    user = _add_user(db, email=f"matrix.{role_key or 'baseline'}@dijitalteam.example")
    if role_key is not None:
        role = get_role_by_key(db, role_key)
        db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
        db.commit()
    key = f"matrix_{role_key or 'baseline'}"
    matrix_seeded["users"][key] = user
    return client_factory(key)


@pytest.mark.parametrize("role_key", [*FIXED_GRANTABLE_ROLES, None])
def test_persona_endpoint_matrix(matrix_seeded, client_factory, role_key):
    client = _persona_client(matrix_seeded, client_factory, role_key)
    granted = _ROLE_GRANTS[role_key]

    for path, family in _ENDPOINTS.items():
        resp = client.get(path)
        if family in granted:
            assert resp.status_code == 200, f"{role_key} expected 200 on {path}, got {resp.status_code}"
        else:
            assert resp.status_code == 403, f"{role_key} expected 403 on {path}, got {resp.status_code}"


def test_unauthenticated_gets_401_not_403(client_factory, matrix_seeded):
    anon = client_factory(None)
    for path in _ENDPOINTS:
        resp = anon.get(path)
        assert resp.status_code == 401, path
