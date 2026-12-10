"""
RBAC core models + catalogue consistency + seed_rbac_catalogue (app/models/rbac.py,
app/repositories/rbac.py). Runs against the create_all-built in-memory schema
(db_session fixture, tests/conftest.py) - the Alembic migration itself is
covered separately by test_migration_rbac_core.py.
"""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.rbac import (
    ALL_PERMISSIONS,
    BASELINE_PERMISSIONS,
    BASELINE_PERSONA_KEY,
    FIXED_GRANTABLE_ROLES,
    PERMISSION_CATALOGUE,
    ROLE_CATALOGUE,
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PERMISSIONS,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_CONTENT_EDITOR,
    ROLE_PORTAL_OPERATIONS_MANAGER,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    ROLES_IMPLYING_ALL_CLIENTS,
    ROLES_IMPLYING_UNRESTRICTED,
    SUPER_ADMIN_ONLY_PERMISSIONS,
    Permission,
    Role,
    RolePermission,
    UserRole,
    permissions_for_role_keys,
)
from app.repositories.rbac import (
    active_role_keys_for_user,
    active_role_keys_for_users,
    get_role_by_key,
    permission_keys_for_role_keys,
    seed_rbac_catalogue,
)


# --------------------------------------------------------------------------- #
# Catalogue self-consistency (pure Python, no DB)                             #
# --------------------------------------------------------------------------- #
def test_baseline_persona_is_not_a_grantable_role():
    assert BASELINE_PERSONA_KEY not in FIXED_GRANTABLE_ROLES
    assert BASELINE_PERSONA_KEY not in ROLE_CATALOGUE
    assert BASELINE_PERSONA_KEY not in ROLE_PERMISSIONS


def test_four_assignable_roles_exactly():
    assert set(FIXED_GRANTABLE_ROLES) == {
        ROLE_ORG_WIDE_VIEWER,
        ROLE_PORTAL_CONTENT_EDITOR,
        ROLE_PORTAL_OPERATIONS_MANAGER,
        ROLE_PORTAL_ADMINISTRATOR,
        ROLE_PORTAL_SUPER_ADMINISTRATOR,  # v2.28.0
    }
    assert set(ROLE_CATALOGUE.keys()) == set(FIXED_GRANTABLE_ROLES)
    assert set(ROLE_PERMISSIONS.keys()) == set(FIXED_GRANTABLE_ROLES)


def test_portal_administrator_holds_every_permission():
    # v2.28.0: every permission EXCEPT the Super-Administrator-only keys.
    assert set(ROLE_PERMISSIONS[ROLE_PORTAL_ADMINISTRATOR]) == set(ALL_PERMISSIONS) - set(
        SUPER_ADMIN_ONLY_PERMISSIONS
    )
    assert set(ROLE_PERMISSIONS[ROLE_PORTAL_SUPER_ADMINISTRATOR]) == set(ALL_PERMISSIONS)


def test_org_wide_viewer_has_no_stored_permissions_only_baseline_plus_scope():
    # ALL_CLIENTS breadth is derived from role membership (app/services/scope.py),
    # never a permission - org_wide_viewer's stored grant list is empty.
    assert ROLE_PERMISSIONS[ROLE_ORG_WIDE_VIEWER] == ()


def test_every_role_permission_is_in_the_catalogue():
    for role_key, perm_keys in ROLE_PERMISSIONS.items():
        for perm_key in perm_keys:
            assert perm_key in PERMISSION_CATALOGUE, f"{perm_key} (role={role_key}) not in PERMISSION_CATALOGUE"


def test_baseline_permissions_are_a_subset_of_the_catalogue_and_not_role_scoped():
    assert set(BASELINE_PERMISSIONS) <= set(ALL_PERMISSIONS)
    # Baseline perms are implicit for every active user - they must never
    # additionally appear in a non-admin role's stored grant list (that would
    # imply they're something a role "adds"). portal_administrator is the one
    # legitimate exception - it stores every permission explicitly.
    for role_key in (ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_CONTENT_EDITOR, ROLE_PORTAL_OPERATIONS_MANAGER):
        assert not (set(ROLE_PERMISSIONS[role_key]) & set(BASELINE_PERMISSIONS))


def test_only_org_wide_viewer_and_administrator_imply_all_clients():
    assert set(ROLES_IMPLYING_ALL_CLIENTS) == {
        ROLE_ORG_WIDE_VIEWER,
        ROLE_PORTAL_ADMINISTRATOR,
        ROLE_PORTAL_SUPER_ADMINISTRATOR,
    }
    assert set(ROLES_IMPLYING_UNRESTRICTED) == {ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR}
    assert set(ROLES_IMPLYING_UNRESTRICTED) <= set(ROLES_IMPLYING_ALL_CLIENTS)


def test_permissions_for_role_keys_unions_correctly():
    assert permissions_for_role_keys(set()) == set()
    assert permissions_for_role_keys({ROLE_ORG_WIDE_VIEWER}) == set()
    combo = permissions_for_role_keys({ROLE_PORTAL_CONTENT_EDITOR, ROLE_PORTAL_OPERATIONS_MANAGER})
    assert combo == set(ROLE_PERMISSIONS[ROLE_PORTAL_CONTENT_EDITOR]) | set(
        ROLE_PERMISSIONS[ROLE_PORTAL_OPERATIONS_MANAGER]
    )
    assert "access.manage" not in combo  # neither role grants it


def test_sixteen_permissions_exactly():
    # v2.10.0 adds 4 new keys (access_lookup.view, team_assignments.view/
    # .manage_assignments/.manage_exclusions) - 26 -> 30. Name kept as-is
    # (historical - the count has grown past "sixteen" through several
    # prior releases too) rather than renamed, to keep the diff minimal.
    # v2.16.0: + client_documents.*; v2.17.0: + merchandise_requests.*; v2.20.0: + merchandise_catalogue.*;
    # v2.25.0: + merchandise_requests.manage; v2.28.0: + employees.back_of_house.view, leave.approve(.all)
    assert len(ALL_PERMISSIONS) == 40
    assert len(set(ALL_PERMISSIONS)) == 40  # no duplicates


# --------------------------------------------------------------------------- #
# ORM shape                                                                    #
# --------------------------------------------------------------------------- #
def test_role_key_is_unique(db_session):
    db_session.add(Role(key="dup", display_name="A", description=""))
    db_session.commit()
    db_session.add(Role(key="dup", display_name="B", description=""))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_permission_key_is_unique(db_session):
    db_session.add(Permission(key="dup.view", description="A"))
    db_session.commit()
    db_session.add(Permission(key="dup.view", description="B"))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_role_permission_edge_and_user_role_round_trip(db_session):
    role = Role(key="r1", display_name="R1", description="")
    perm = Permission(key="p1.view", description="")
    db_session.add_all([role, perm])
    db_session.flush()
    db_session.add(RolePermission(role_id=role.id, permission_id=perm.id))
    db_session.commit()

    assert db_session.query(RolePermission).count() == 1

    user_id = uuid.uuid4()  # no FK enforcement needed for this shape test
    ur = UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at)
    db_session.add(ur)
    db_session.commit()

    assert ur.revoked_at is None
    assert db_session.query(UserRole).filter(UserRole.user_id == user_id).count() == 1


# --------------------------------------------------------------------------- #
# UserRole (user_id, role_id) database-level uniqueness invariant             #
# --------------------------------------------------------------------------- #
def _seed_one_role(db_session, key: str = "r1") -> Role:
    role = Role(key=key, display_name=key, description="")
    db_session.add(role)
    db_session.commit()
    return role


def test_duplicate_user_id_role_id_rows_are_rejected_by_the_database(db_session):
    role = _seed_one_role(db_session)
    user_id = uuid.uuid4()

    db_session.add(UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at))
    db_session.commit()

    db_session.add(UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.query(UserRole).filter(UserRole.user_id == user_id).count() == 1


def test_duplicate_rejected_even_when_the_first_row_is_revoked(db_session):
    """
    The UNIQUE constraint is on (user_id, role_id) alone - not filtered by
    revoked_at - so a second INSERT for the same pair is rejected even while
    the existing row is revoked. This is deliberate: a re-grant must UPDATE
    (reactivate) the existing row, never INSERT a second one.
    """
    role = _seed_one_role(db_session)
    user_id = uuid.uuid4()

    first = UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at)
    db_session.add(first)
    db_session.commit()
    first.revoked_at = role.created_at
    db_session.commit()

    db_session.add(UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    assert db_session.query(UserRole).filter(UserRole.user_id == user_id).count() == 1


def test_one_user_can_hold_several_different_roles(db_session):
    role_a = _seed_one_role(db_session, "role-a")
    role_b = _seed_one_role(db_session, "role-b")
    user_id = uuid.uuid4()

    db_session.add_all(
        [
            UserRole(user_id=user_id, role_id=role_a.id, granted_at=role_a.created_at),
            UserRole(user_id=user_id, role_id=role_b.id, granted_at=role_b.created_at),
        ]
    )
    db_session.commit()  # must not raise

    assert db_session.query(UserRole).filter(UserRole.user_id == user_id).count() == 2


def test_one_role_can_be_held_by_several_users(db_session):
    role = _seed_one_role(db_session)
    user_a, user_b = uuid.uuid4(), uuid.uuid4()

    db_session.add_all(
        [
            UserRole(user_id=user_a, role_id=role.id, granted_at=role.created_at),
            UserRole(user_id=user_b, role_id=role.id, granted_at=role.created_at),
        ]
    )
    db_session.commit()  # must not raise

    assert db_session.query(UserRole).filter(UserRole.role_id == role.id).count() == 2


def test_a_revoked_row_can_be_reactivated_without_creating_another_row(db_session):
    role = _seed_one_role(db_session)
    user_id = uuid.uuid4()
    granted_by, revoked_by = uuid.uuid4(), uuid.uuid4()

    ur = UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at, granted_by_user_id=granted_by)
    db_session.add(ur)
    db_session.commit()
    row_id = ur.id

    # revoke: UPDATE the existing row, never insert a second one
    ur.revoked_at = role.created_at
    ur.revoked_by_user_id = revoked_by
    db_session.commit()
    assert db_session.query(UserRole).filter(UserRole.user_id == user_id).count() == 1

    # re-grant: reactivate the SAME row
    ur.revoked_at = None
    ur.revoked_by_user_id = None
    ur.granted_at = role.created_at
    db_session.commit()

    rows = db_session.query(UserRole).filter(UserRole.user_id == user_id, UserRole.role_id == role.id).all()
    assert len(rows) == 1
    assert rows[0].id == row_id  # same physical row throughout - never re-inserted
    assert rows[0].revoked_at is None


# --------------------------------------------------------------------------- #
# seed_rbac_catalogue + read repositories                                     #
# --------------------------------------------------------------------------- #
def test_seed_rbac_catalogue_populates_expected_counts(db_session):
    seed_rbac_catalogue(db_session)

    assert db_session.query(Permission).count() == 40  # 2.25.0: 37; 2.28.0: 40
    assert db_session.query(Role).count() == 5
    total_edges = sum(len(v) for v in ROLE_PERMISSIONS.values())
    assert db_session.query(RolePermission).count() == total_edges


def test_seed_rbac_catalogue_is_idempotent(db_session):
    seed_rbac_catalogue(db_session)
    seed_rbac_catalogue(db_session)

    assert db_session.query(Permission).count() == 40  # 2.25.0: 37; 2.28.0: 40
    assert db_session.query(Role).count() == 5
    total_edges = sum(len(v) for v in ROLE_PERMISSIONS.values())
    assert db_session.query(RolePermission).count() == total_edges


def test_administrator_role_has_edges_to_all_permissions(db_session):
    seed_rbac_catalogue(db_session)
    admin_role = get_role_by_key(db_session, ROLE_PORTAL_ADMINISTRATOR)
    assert admin_role is not None
    granted = permission_keys_for_role_keys(db_session, {ROLE_PORTAL_ADMINISTRATOR})
    assert granted == set(ALL_PERMISSIONS) - set(SUPER_ADMIN_ONLY_PERMISSIONS)
    super_granted = permission_keys_for_role_keys(db_session, {ROLE_PORTAL_SUPER_ADMINISTRATOR})
    assert super_granted == set(ALL_PERMISSIONS)


def test_org_wide_viewer_role_exists_with_zero_edges(db_session):
    seed_rbac_catalogue(db_session)
    role = get_role_by_key(db_session, ROLE_ORG_WIDE_VIEWER)
    assert role is not None
    assert permission_keys_for_role_keys(db_session, {ROLE_ORG_WIDE_VIEWER}) == set()


def test_get_role_by_key_returns_none_for_unknown_key(db_session):
    seed_rbac_catalogue(db_session)
    assert get_role_by_key(db_session, "not_a_real_role") is None


def test_active_role_keys_for_user_excludes_revoked_grants(db_session):
    seed_rbac_catalogue(db_session)
    role = get_role_by_key(db_session, ROLE_PORTAL_CONTENT_EDITOR)
    user_id = uuid.uuid4()

    active = UserRole(user_id=user_id, role_id=role.id, granted_at=role.created_at)
    db_session.add(active)
    db_session.commit()

    assert active_role_keys_for_user(db_session, user_id) == {ROLE_PORTAL_CONTENT_EDITOR}

    active.revoked_at = active.granted_at
    db_session.commit()

    assert active_role_keys_for_user(db_session, user_id) == set()


def test_active_role_keys_for_user_unions_multiple_roles(db_session):
    seed_rbac_catalogue(db_session)
    editor = get_role_by_key(db_session, ROLE_PORTAL_CONTENT_EDITOR)
    ops = get_role_by_key(db_session, ROLE_PORTAL_OPERATIONS_MANAGER)
    user_id = uuid.uuid4()

    db_session.add_all(
        [
            UserRole(user_id=user_id, role_id=editor.id, granted_at=editor.created_at),
            UserRole(user_id=user_id, role_id=ops.id, granted_at=ops.created_at),
        ]
    )
    db_session.commit()

    assert active_role_keys_for_user(db_session, user_id) == {
        ROLE_PORTAL_CONTENT_EDITOR,
        ROLE_PORTAL_OPERATIONS_MANAGER,
    }
    granted = permission_keys_for_role_keys(
        db_session, {ROLE_PORTAL_CONTENT_EDITOR, ROLE_PORTAL_OPERATIONS_MANAGER}
    )
    assert granted == set(ROLE_PERMISSIONS[ROLE_PORTAL_CONTENT_EDITOR]) | set(
        ROLE_PERMISSIONS[ROLE_PORTAL_OPERATIONS_MANAGER]
    )


def test_active_role_keys_for_users_is_a_batched_form_with_every_id_present(db_session):
    seed_rbac_catalogue(db_session)
    editor = get_role_by_key(db_session, ROLE_PORTAL_CONTENT_EDITOR)
    ops = get_role_by_key(db_session, ROLE_PORTAL_OPERATIONS_MANAGER)
    u_editor, u_multi, u_none = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    revoked = UserRole(user_id=u_multi, role_id=ops.id, granted_at=ops.created_at)
    revoked.revoked_at = ops.created_at
    db_session.add_all(
        [
            UserRole(user_id=u_editor, role_id=editor.id, granted_at=editor.created_at),
            UserRole(user_id=u_multi, role_id=editor.id, granted_at=editor.created_at),
            revoked,
        ]
    )
    db_session.commit()

    out = active_role_keys_for_users(db_session, [u_editor, u_multi, u_none])
    assert out == {
        u_editor: {ROLE_PORTAL_CONTENT_EDITOR},
        u_multi: {ROLE_PORTAL_CONTENT_EDITOR},  # the revoked ops grant is excluded
        u_none: set(),  # every requested id is present, even with no grants
    }
    assert active_role_keys_for_users(db_session, []) == {}
