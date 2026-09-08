"""
app/core/request_cache.py - Session-scoped memoisation - and the two callers
that use it on the admin hot path (compute_permissions,
resolve_effective_config): a value is computed once per Session and recomputed
after a mutation of the rows it depends on, including a direct ORM mutation that
bypasses the repo helpers.
"""
from app.core.request_cache import cached, invalidate
from app.models.rbac import ROLE_PORTAL_CONTENT_EDITOR, UserRole
from app.models.user import User
from app.repositories.rbac import get_role_by_key, grant_role, revoke_role, seed_rbac_catalogue
from app.services.permissions import compute_permissions

PERM_DASHBOARD_CONTENT_VIEW = "dashboard_content.view"


def _make_user(db, *, email="rc@example.com", is_active=True, is_portal_admin=False):
    u = User(
        entra_object_id=f"oid-{email}", email=email, email_normalized=email,
        display_name=email, is_active=is_active, is_portal_admin=is_portal_admin,
    )
    db.add(u)
    db.commit()
    return u


def test_cached_computes_once_then_serves_from_cache(db_session):
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        return calls["n"]

    assert cached(db_session, ("k",), factory) == 1
    assert cached(db_session, ("k",), factory) == 1  # served from cache, factory not re-run
    assert calls["n"] == 1
    assert cached(db_session, ("other",), factory) == 2  # a different key is its own entry


def test_invalidate_by_prefix_and_all(db_session):
    cached(db_session, ("perms", "a"), lambda: "A")
    cached(db_session, ("perms", "b"), lambda: "B")
    cached(db_session, ("eff_cfg",), lambda: "C")

    invalidate(db_session, "perms")
    assert cached(db_session, ("perms", "a"), lambda: "A2") == "A2"  # recomputed
    assert cached(db_session, ("eff_cfg",), lambda: "C2") == "C"  # untouched

    invalidate(db_session)  # no prefixes = clear everything
    assert cached(db_session, ("eff_cfg",), lambda: "C3") == "C3"


def test_compute_permissions_is_memoised_per_session(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)

    first = compute_permissions(db_session, user)
    second = compute_permissions(db_session, user)
    assert first is second  # identical object -> served from the request cache


def test_memo_busts_on_repo_grant_and_revoke(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)

    assert not compute_permissions(db_session, user).has(PERM_DASHBOARD_CONTENT_VIEW)

    grant_role(db_session, user_id=user.id, role_key=ROLE_PORTAL_CONTENT_EDITOR, granted_by_user_id=user.id)
    db_session.commit()
    assert compute_permissions(db_session, user).has(PERM_DASHBOARD_CONTENT_VIEW)

    revoke_role(db_session, user_id=user.id, role_key=ROLE_PORTAL_CONTENT_EDITOR, revoked_by_user_id=user.id)
    db_session.commit()
    assert not compute_permissions(db_session, user).has(PERM_DASHBOARD_CONTENT_VIEW)


def test_memo_busts_on_direct_orm_mutation(db_session):
    """A mutation that never touches the repo helpers (grant.revoked_at = ...) must still bust the memo."""
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)
    role = get_role_by_key(db_session, ROLE_PORTAL_CONTENT_EDITOR)
    grant = UserRole(user_id=user.id, role_id=role.id, granted_at=user.created_at)
    db_session.add(grant)
    db_session.commit()
    assert compute_permissions(db_session, user).has(PERM_DASHBOARD_CONTENT_VIEW)

    grant.revoked_at = user.created_at
    db_session.commit()
    assert not compute_permissions(db_session, user).has(PERM_DASHBOARD_CONTENT_VIEW)


def test_memo_busts_on_is_portal_admin_flip(db_session):
    seed_rbac_catalogue(db_session)
    user = _make_user(db_session)
    assert not compute_permissions(db_session, user).has("access.manage")

    user.is_portal_admin = True
    db_session.commit()
    assert compute_permissions(db_session, user).has("access.manage")
