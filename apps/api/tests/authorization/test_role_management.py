"""
POST /api/v1/admin/users/{id}/roles + DELETE .../roles/{role_key} - grant and
revoke one of the four fixed, assignable RBAC roles. Backend-enforced safety
rules (architecture plan §10):

  * only a Portal Administrator may grant/revoke a role (403 otherwise, even
    for another admin.py caller who somehow held access.manage without it -
    not reachable today since access.manage is undelegated, but checked
    explicitly per the confirmed decision);
  * the protected owner cannot lose the portal_administrator role (403);
  * an admin cannot remove their own portal_administrator role in-session
    (403);
  * the last active full admin - by EITHER signal, the legacy boolean or a
    role grant - cannot be demoted via this route either (409);
  * only a fixed, grantable role key is accepted (400);
  * grant/revoke + audit are atomic;
  * every change is audited with old_roles/new_roles.
"""
import uuid

from app.core.protected_admin import PROTECTED_OWNER_EMAIL_NORMALIZED, PROTECTED_OWNER_ENTRA_OID
from app.models.audit import AuditEvent
from app.models.rbac import (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_CONTENT_EDITOR,
    UserRole,
)
from app.models.user import User
from app.repositories.rbac import active_role_keys_for_user, get_role_by_key, seed_rbac_catalogue


def _add_user(db, *, email, is_admin=False, is_active=True, is_protected=False, entra_oid=None):
    user = User(
        entra_object_id=entra_oid or f"oid-{uuid.uuid4()}",
        email=email,
        email_normalized=email,
        display_name=email,
        is_portal_admin=is_admin,
        is_active=is_active,
        is_protected=is_protected,
    )
    db.add(user)
    db.commit()
    return user


def _seeded_db(seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    return db


def test_admin_can_grant_a_role(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="editor.candidate@acme.example")
    admin = client_factory("admin")

    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    assert resp.status_code == 201
    assert resp.json()["roles"] == [ROLE_PORTAL_CONTENT_EDITOR]
    assert active_role_keys_for_user(db, target.id) == {ROLE_PORTAL_CONTENT_EDITOR}

    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "role.granted", AuditEvent.target_id == str(target.id))
        .all()
    )
    assert len(events) == 1
    assert events[0].details == {
        "role": ROLE_PORTAL_CONTENT_EDITOR,
        "old_roles": [],
        "new_roles": [ROLE_PORTAL_CONTENT_EDITOR],
    }


def test_granting_an_already_active_role_is_idempotent_no_duplicate_audit(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="editor.candidate@acme.example")
    admin = client_factory("admin")

    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    assert resp.status_code == 201

    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "role.granted", AuditEvent.target_id == str(target.id))
        .all()
    )
    assert len(events) == 1  # not 2
    role = get_role_by_key(db, ROLE_PORTAL_CONTENT_EDITOR)
    rows = db.query(UserRole).filter(UserRole.user_id == target.id, UserRole.role_id == role.id).all()
    assert len(rows) == 1  # not a second row


def test_admin_can_revoke_a_role(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="editor.candidate@acme.example")
    admin = client_factory("admin")
    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})

    resp = admin.delete(f"/api/v1/admin/users/{target.id}/roles/{ROLE_PORTAL_CONTENT_EDITOR}")
    assert resp.status_code == 200
    assert resp.json()["roles"] == []
    assert active_role_keys_for_user(db, target.id) == set()

    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "role.revoked", AuditEvent.target_id == str(target.id))
        .all()
    )
    assert len(events) == 1


def test_a_revoked_then_regranted_role_reuses_the_same_row(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="editor.candidate@acme.example")
    admin = client_factory("admin")

    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    role = get_role_by_key(db, ROLE_PORTAL_CONTENT_EDITOR)
    original_row = db.query(UserRole).filter(UserRole.user_id == target.id, UserRole.role_id == role.id).first()
    original_row_id = original_row.id

    admin.delete(f"/api/v1/admin/users/{target.id}/roles/{ROLE_PORTAL_CONTENT_EDITOR}")
    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})

    rows = db.query(UserRole).filter(UserRole.user_id == target.id, UserRole.role_id == role.id).all()
    assert len(rows) == 1
    assert rows[0].id == original_row_id
    assert rows[0].revoked_at is None


def test_a_user_can_hold_several_roles_at_once(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="dual.role@acme.example")
    admin = client_factory("admin")

    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_ORG_WIDE_VIEWER})
    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})

    assert set(resp.json()["roles"]) == {ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_CONTENT_EDITOR}


def test_unknown_role_key_is_rejected(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="nobody@acme.example")
    admin = client_factory("admin")

    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": "super_admin"})
    assert resp.status_code == 400

    resp2 = admin.delete(f"/api/v1/admin/users/{target.id}/roles/super_admin")
    assert resp2.status_code == 400


def test_portal_user_baseline_persona_is_not_a_grantable_role_key(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="nobody@acme.example")
    admin = client_factory("admin")

    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": "portal_user"})
    assert resp.status_code == 400


def test_cannot_grant_a_role_to_an_inactive_user(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="dormant@acme.example", is_active=False)
    admin = client_factory("admin")

    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    assert resp.status_code == 400


def test_unknown_user_id_is_404(client_factory, seeded):
    _seeded_db(seeded)
    admin = client_factory("admin")
    resp = admin.post(f"/api/v1/admin/users/{uuid.uuid4()}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    assert resp.status_code == 404


def test_a_non_admin_cannot_grant_or_revoke_roles(client_factory, seeded):
    _seeded_db(seeded)
    non_admin = client_factory("client_user_a")
    resp = non_admin.post(
        f"/api/v1/admin/users/{seeded['users']['client_user_a'].id}/roles",
        json={"role_key": ROLE_PORTAL_CONTENT_EDITOR},
    )
    assert resp.status_code == 403


def test_protected_owner_cannot_lose_the_administrator_role(client_factory, seeded):
    db = _seeded_db(seeded)
    owner = _add_user(
        db,
        email=PROTECTED_OWNER_EMAIL_NORMALIZED,
        is_admin=True,
        is_protected=True,
        entra_oid=PROTECTED_OWNER_ENTRA_OID,
    )
    role = get_role_by_key(db, ROLE_PORTAL_ADMINISTRATOR)
    db.add(UserRole(user_id=owner.id, role_id=role.id, granted_at=owner.created_at))
    db.commit()
    admin = client_factory("admin")

    resp = admin.delete(f"/api/v1/admin/users/{owner.id}/roles/{ROLE_PORTAL_ADMINISTRATOR}")
    assert resp.status_code == 403
    assert active_role_keys_for_user(db, owner.id) == {ROLE_PORTAL_ADMINISTRATOR}


def test_admin_cannot_remove_their_own_administrator_role(client_factory, seeded):
    db = _seeded_db(seeded)
    role = get_role_by_key(db, ROLE_PORTAL_ADMINISTRATOR)
    admin_user = seeded["users"]["admin"]
    db.add(UserRole(user_id=admin_user.id, role_id=role.id, granted_at=admin_user.created_at))
    db.commit()
    admin = client_factory("admin")

    resp = admin.delete(f"/api/v1/admin/users/{admin_user.id}/roles/{ROLE_PORTAL_ADMINISTRATOR}")
    assert resp.status_code == 403


def test_count_other_active_full_admins_is_union_aware(seeded):
    """
    architecture plan §10: the last-admin safeguard must count a "full
    admin" by EITHER signal - the legacy is_portal_admin boolean OR an
    active portal_administrator role grant - so revoking one signal can't
    leave zero admins while the other still stands. Unit-tested directly
    against the repository function (not via HTTP): require_permission's
    is_active gate means an inactive actor can no longer even reach the
    handler that calls this (a genuine tightening - see
    test_portal_admin_management.py), so the only way to exercise the
    union-awareness itself is at this layer, exactly like the existing
    test_last_admin_count_filter_compiles_to_valid_mssql_syntax test proves
    the query's dialect-safety independently of the HTTP layer.
    """
    from app.repositories.rbac import count_other_active_full_admins

    db = _seeded_db(seeded)
    role_only_admin = _add_user(db, email="role.only.admin@dijitalteam.example")
    role = get_role_by_key(db, ROLE_PORTAL_ADMINISTRATOR)
    db.add(UserRole(user_id=role_only_admin.id, role_id=role.id, granted_at=role_only_admin.created_at))
    seeded["users"]["admin"].is_active = False
    db.commit()

    # Excluding role_only_admin itself: the seed "admin" is a boolean admin
    # but INACTIVE (doesn't count), and no one else is an admin by either
    # signal - the role-based admin is the sole active full admin.
    assert count_other_active_full_admins(db, exclude_user_id=role_only_admin.id) == 0

    # Reactivating the seed admin makes it count again (boolean signal).
    seeded["users"]["admin"].is_active = True
    db.commit()
    assert count_other_active_full_admins(db, exclude_user_id=role_only_admin.id) == 1

    # And a second role-only admin also counts (role signal, not just the
    # boolean) - deactivate the seed admin again to isolate it.
    seeded["users"]["admin"].is_active = False
    second_role_admin = _add_user(db, email="second.role.admin@dijitalteam.example")
    db.add(UserRole(user_id=second_role_admin.id, role_id=role.id, granted_at=second_role_admin.created_at))
    db.commit()
    assert count_other_active_full_admins(db, exclude_user_id=role_only_admin.id) == 1
    assert active_role_keys_for_user(db, role_only_admin.id) == {ROLE_PORTAL_ADMINISTRATOR}


# ---------------------------------------------------------------------------
# The admin user list / detail expose each user's active role keys, so the
# Management console can show and edit roles in context (no N+1, no extra
# round-trip). Same union the /me resolver applies: portal_administrator is
# always present while is_portal_admin is set.
# ---------------------------------------------------------------------------


def test_user_list_includes_active_role_keys(client_factory, seeded):
    db = _seeded_db(seeded)
    editor = _add_user(db, email="editor@acme.example")
    both = _add_user(db, email="viewer.editor@acme.example")
    for key in (ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_CONTENT_EDITOR):
        db.add(UserRole(user_id=both.id, role_id=get_role_by_key(db, key).id, granted_at=both.created_at))
    db.add(
        UserRole(
            user_id=editor.id,
            role_id=get_role_by_key(db, ROLE_PORTAL_CONTENT_EDITOR).id,
            granted_at=editor.created_at,
        )
    )
    db.commit()

    rows = {u["email"]: u for u in client_factory("admin").get("/api/v1/admin/users").json()}
    assert rows["editor@acme.example"]["roles"] == [ROLE_PORTAL_CONTENT_EDITOR]
    assert rows["viewer.editor@acme.example"]["roles"] == sorted(
        [ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_CONTENT_EDITOR]
    )
    # A user with no grants reports an empty list, never null / missing.
    assert rows["orphan@example.com"]["roles"] == []


def test_user_roles_field_folds_in_the_is_portal_admin_shim(client_factory, seeded):
    db = _seeded_db(seeded)
    # The seed "admin" is is_portal_admin=True but has NO user_roles row.
    admin_user = seeded["users"]["admin"]
    assert active_role_keys_for_user(db, admin_user.id) == set()

    rows = {u["email"]: u for u in client_factory("admin").get("/api/v1/admin/users").json()}
    assert ROLE_PORTAL_ADMINISTRATOR in rows["admin@example.com"]["roles"]

    detail = client_factory("admin").get(f"/api/v1/admin/users/{admin_user.id}").json()
    assert ROLE_PORTAL_ADMINISTRATOR in detail["roles"]


def test_user_detail_includes_active_role_keys(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="ops@acme.example")
    db.add(
        UserRole(
            user_id=target.id,
            role_id=get_role_by_key(db, ROLE_ORG_WIDE_VIEWER).id,
            granted_at=target.created_at,
        )
    )
    db.commit()

    detail = client_factory("admin").get(f"/api/v1/admin/users/{target.id}").json()
    assert detail["roles"] == [ROLE_ORG_WIDE_VIEWER]


def test_a_revoked_role_grant_is_not_reported_as_active(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="was.editor@acme.example")
    admin = client_factory("admin")
    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})
    admin.delete(f"/api/v1/admin/users/{target.id}/roles/{ROLE_PORTAL_CONTENT_EDITOR}")

    rows = {u["email"]: u for u in admin.get("/api/v1/admin/users").json()}
    assert rows["was.editor@acme.example"]["roles"] == []


def test_grant_then_list_reflects_the_new_role_without_an_extra_call(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="fresh@acme.example")
    admin = client_factory("admin")

    grant = admin.post(
        f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_ORG_WIDE_VIEWER}
    )
    assert grant.status_code == 201

    rows = {u["email"]: u for u in admin.get("/api/v1/admin/users").json()}
    assert rows["fresh@acme.example"]["roles"] == [ROLE_ORG_WIDE_VIEWER]


def test_role_granted_audit_details_expose_only_safe_role_information(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="audited@acme.example")
    admin = client_factory("admin")
    admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_CONTENT_EDITOR})

    timeline = admin.get("/api/v1/admin/audit-timeline").json()["entries"]
    entry = next(e for e in timeline if e["action_label"] == "Role Granted")
    # exactly the three role-history keys the UI needs - no PII, no tokens
    assert set(entry["details"].keys()) == {"role", "old_roles", "new_roles"}
    assert entry["details"]["role"] == ROLE_PORTAL_CONTENT_EDITOR
