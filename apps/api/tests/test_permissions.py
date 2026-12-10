"""
app/services/permissions.py::compute_permissions - the RBAC counterpart to
scope.py's compute_scope(). Runs against the create_all in-memory schema
(db_session fixture).
"""
from app.api.deps import get_permissions
from app.models.rbac import (
    ADMINISTRATOR_PERMISSIONS,
    BASELINE_PERMISSIONS,
    PERM_DASHBOARD_CONTENT_MANAGE,
    PERM_DASHBOARD_CONTENT_VIEW,
    PERM_SYNC_RUN,
    PERM_SYNC_VIEW,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_CONTENT_EDITOR,
    ROLE_PORTAL_OPERATIONS_MANAGER,
    UserRole,
)
from app.models.user import User
from app.models.view_as import TARGET_KIND_PROSPECTIVE, ViewAsSession
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue
from app.services.permissions import EMPTY_PERMISSION_SET, compute_permissions


def _make_user(db_session, **overrides) -> User:
    defaults = dict(
        entra_object_id=f"oid-{overrides.get('email', 'x')}",
        email="user@example.com",
        email_normalized="user@example.com",
        display_name="Test User",
        is_active=True,
    )
    defaults.update(overrides)
    user = User(**defaults)
    db_session.add(user)
    db_session.commit()
    return user


def _grant(db_session, user, role_key):
    role = get_role_by_key(db_session, role_key)
    db_session.add(UserRole(user_id=user.id, role_id=role.id, granted_at=user.created_at))
    db_session.commit()


def test_a_plain_active_user_gets_only_the_baseline(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)

    result = compute_permissions(db_session, user)

    assert result.permissions == set(BASELINE_PERMISSIONS)
    assert result.roles == set()


def test_a_role_grant_adds_to_the_baseline(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)
    _grant(db_session, user, ROLE_PORTAL_CONTENT_EDITOR)

    result = compute_permissions(db_session, user)

    assert result.permissions == set(BASELINE_PERMISSIONS) | {
        PERM_DASHBOARD_CONTENT_VIEW,
        PERM_DASHBOARD_CONTENT_MANAGE,
    }
    assert result.roles == {ROLE_PORTAL_CONTENT_EDITOR}
    assert result.has(PERM_DASHBOARD_CONTENT_VIEW)
    assert not result.has(PERM_SYNC_VIEW)


def test_multiple_role_grants_union(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)
    _grant(db_session, user, ROLE_PORTAL_CONTENT_EDITOR)
    _grant(db_session, user, ROLE_PORTAL_OPERATIONS_MANAGER)

    result = compute_permissions(db_session, user)

    assert result.roles == {ROLE_PORTAL_CONTENT_EDITOR, ROLE_PORTAL_OPERATIONS_MANAGER}
    assert result.has_all([PERM_DASHBOARD_CONTENT_VIEW, PERM_SYNC_VIEW, PERM_SYNC_RUN])
    assert "access.manage" not in result.permissions  # neither role grants it


def test_a_revoked_role_grant_no_longer_contributes(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)
    role = get_role_by_key(db_session, ROLE_PORTAL_CONTENT_EDITOR)
    grant = UserRole(user_id=user.id, role_id=role.id, granted_at=user.created_at)
    db_session.add(grant)
    db_session.commit()

    assert compute_permissions(db_session, user).has(PERM_DASHBOARD_CONTENT_VIEW)

    grant.revoked_at = user.created_at
    db_session.commit()

    result = compute_permissions(db_session, user)
    assert not result.has(PERM_DASHBOARD_CONTENT_VIEW)
    assert result.permissions == set(BASELINE_PERMISSIONS)
    assert result.roles == set()


def test_is_portal_admin_shim_grants_every_permission_regardless_of_stored_roles(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session, is_portal_admin=True)

    result = compute_permissions(db_session, user)

    # v2.28.0: the shim grants ADMINISTRATOR_PERMISSIONS, never the Super-only keys.
    assert result.permissions == set(ADMINISTRATOR_PERMISSIONS)
    assert ROLE_PORTAL_ADMINISTRATOR in result.roles


def test_is_portal_admin_shim_wins_even_with_an_unrelated_stored_role(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session, is_portal_admin=True)
    _grant(db_session, user, ROLE_PORTAL_CONTENT_EDITOR)

    result = compute_permissions(db_session, user)

    # v2.28.0: the shim grants ADMINISTRATOR_PERMISSIONS, never the Super-only keys.
    assert result.permissions == set(ADMINISTRATOR_PERMISSIONS)
    assert result.roles == {ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_CONTENT_EDITOR}


def test_inactive_user_gets_the_empty_permission_set(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session, is_active=False, is_portal_admin=True)

    result = compute_permissions(db_session, user)

    assert result == EMPTY_PERMISSION_SET


def test_no_catalogue_seeded_still_yields_the_baseline_for_an_ordinary_user(db_session):
    # roles/permissions tables exist (create_all) but are empty - matches an
    # environment/schema the RBAC migration hasn't reached yet.
    user = _make_user(db_session)
    result = compute_permissions(db_session, user)
    assert result.permissions == set(BASELINE_PERMISSIONS)
    assert result.roles == set()


def test_get_permissions_dependency_returns_empty_set_for_a_prospective_session(db_session):
    """
    A PROSPECTIVE View-As session (Task 5 preview) has no `users` row of its
    own - get_permissions must never fall back to the previewing admin's own
    permissions, and must never fabricate any for the previewed identity.
    """
    seed_rbac_catalogue(db_session)
    admin = _make_user(
        db_session, is_portal_admin=True, email="admin@example.com", email_normalized="admin@example.com"
    )
    prospective_session = ViewAsSession(target_kind=TARGET_KIND_PROSPECTIVE)

    result = get_permissions(effective_user=admin, session=prospective_session, db=db_session)

    assert result == EMPTY_PERMISSION_SET
