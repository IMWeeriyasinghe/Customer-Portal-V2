"""
PUT /api/v1/admin/users/{id}/roles - the bulk "set roles to exactly this set"
form the Management role editor calls instead of N sequential POST/DELETE
round-trips. Diffs against the current active set; one audit event per delta;
the portal_administrator removal guards (protected owner, no self-demote,
last-admin) still apply; unchanged set is a no-op.
"""
import uuid

from app.models.audit import AuditEvent
from app.models.rbac import (
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_CONTENT_EDITOR,
    ROLE_PORTAL_OPERATIONS_MANAGER,
)
from app.models.user import User
from app.repositories.rbac import active_role_keys_for_user, seed_rbac_catalogue


def _add_user(db, *, email, is_admin=False, is_active=True):
    user = User(
        entra_object_id=f"oid-{uuid.uuid4()}", email=email, email_normalized=email,
        display_name=email, is_portal_admin=is_admin, is_active=is_active,
    )
    db.add(user)
    db.commit()
    return user


def _seeded_db(seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    return db


def _put_roles(client, user_id, keys):
    return client.put(f"/api/v1/admin/users/{user_id}/roles", json={"role_keys": keys})


def test_sets_roles_to_exactly_the_given_set_in_one_call(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.target@acme.example")
    admin = client_factory("admin")

    resp = _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR, ROLE_PORTAL_OPERATIONS_MANAGER])
    assert resp.status_code == 200
    assert set(resp.json()["roles"]) == {ROLE_PORTAL_CONTENT_EDITOR, ROLE_PORTAL_OPERATIONS_MANAGER}

    # Now drop one and add another - single call, computes the diff.
    resp = _put_roles(admin, target.id, [ROLE_PORTAL_OPERATIONS_MANAGER, ROLE_ORG_WIDE_VIEWER])
    assert resp.status_code == 200
    assert set(resp.json()["roles"]) == {ROLE_PORTAL_OPERATIONS_MANAGER, ROLE_ORG_WIDE_VIEWER}
    assert active_role_keys_for_user(db, target.id) == {ROLE_PORTAL_OPERATIONS_MANAGER, ROLE_ORG_WIDE_VIEWER}


def test_one_audit_event_per_delta(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.audit@acme.example")
    admin = client_factory("admin")

    _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR])
    db.query(AuditEvent).delete()
    db.commit()

    _put_roles(admin, target.id, [ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_OPERATIONS_MANAGER])
    actions = sorted(
        (e.action, e.details.get("role")) for e in db.query(AuditEvent).all()
    )
    # content_editor removed; org_wide_viewer + operations_manager added
    assert actions == [
        ("role.granted", ROLE_ORG_WIDE_VIEWER),
        ("role.granted", ROLE_PORTAL_OPERATIONS_MANAGER),
        ("role.revoked", ROLE_PORTAL_CONTENT_EDITOR),
    ]


def test_unchanged_set_is_a_noop_with_no_audit(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.noop@acme.example")
    admin = client_factory("admin")
    _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR])
    db.query(AuditEvent).delete()
    db.commit()

    resp = _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR])
    assert resp.status_code == 200
    assert db.query(AuditEvent).count() == 0


def test_unknown_role_key_is_400(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.badkey@acme.example")
    admin = client_factory("admin")
    resp = _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR, "not_a_real_role"])
    assert resp.status_code == 400


def test_granting_a_role_to_an_inactive_user_is_400(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.inactive@acme.example", is_active=False)
    admin = client_factory("admin")
    resp = _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR])
    assert resp.status_code == 400


def test_cannot_remove_own_portal_administrator_role(client_factory, seeded):
    db = _seeded_db(seeded)
    admin_user = seeded["users"]["admin"]
    # give the admin the actual role row so the bulk diff sees a removal
    from app.repositories.rbac import grant_role

    grant_role(db, user_id=admin_user.id, role_key=ROLE_PORTAL_ADMINISTRATOR, granted_by_user_id=admin_user.id)
    db.commit()
    admin = client_factory("admin")

    resp = _put_roles(admin, admin_user.id, [ROLE_PORTAL_CONTENT_EDITOR])  # drops portal_administrator
    assert resp.status_code == 403


def test_protected_owner_cannot_be_demoted_via_bulk(client_factory, seeded):
    db = _seeded_db(seeded)
    from app.core.protected_admin import PROTECTED_OWNER_EMAIL_NORMALIZED, PROTECTED_OWNER_ENTRA_OID
    from app.repositories.rbac import grant_role

    owner = _add_user(db, email="owner@dijitalteam.example", is_admin=True)
    owner.entra_object_id = PROTECTED_OWNER_ENTRA_OID
    owner.email_normalized = PROTECTED_OWNER_EMAIL_NORMALIZED
    grant_role(db, user_id=owner.id, role_key=ROLE_PORTAL_ADMINISTRATOR, granted_by_user_id=owner.id)
    db.commit()

    resp = _put_roles(client_factory("admin"), owner.id, [ROLE_PORTAL_CONTENT_EDITOR])
    assert resp.status_code == 403


def test_requires_portal_administrator_actor(client_factory, seeded):
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.actor@acme.example")
    # a content editor is not a portal administrator
    editor = seeded["users"]["client_user_a"]
    from app.repositories.rbac import grant_role

    grant_role(db, user_id=editor.id, role_key=ROLE_PORTAL_CONTENT_EDITOR, granted_by_user_id=editor.id)
    db.commit()
    resp = _put_roles(client_factory("client_user_a"), target.id, [ROLE_ORG_WIDE_VIEWER])
    assert resp.status_code == 403


# --- authoritative response shape (Issue 1 fix) ------------------------------


def test_put_roles_returns_the_full_authoritative_admin_user(client_factory, seeded):
    """The PUT now returns the same AdminUserOut the list/detail endpoints
    emit - so the client can apply it directly. It carries the effective role
    set, a fresh access_basis, and the identity flags (not just {user_id, roles})."""
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.shape@acme.example")
    admin = client_factory("admin")

    body = _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR]).json()
    assert body["id"] == str(target.id)
    assert set(body["roles"]) == {ROLE_PORTAL_CONTENT_EDITOR}
    assert body["is_portal_admin"] is False
    assert body["is_active"] is True
    assert body["is_protected"] is False
    # access_basis reflects the just-granted role and is never empty.
    assert "baseline" in body["access_basis"]
    assert f"role:{ROLE_PORTAL_CONTENT_EDITOR}" in body["access_basis"]
    assert "direct_permission_keys" in body


def test_put_roles_response_matches_list_and_detail_for_the_same_user(client_factory, seeded):
    """One shared serializer: the PUT response's AdminUserOut fields are
    identical to what GET /admin/users and GET /admin/users/{id} return."""
    db = _seeded_db(seeded)
    target = _add_user(db, email="bulk.consistent@acme.example")
    admin = client_factory("admin")

    put_body = _put_roles(
        admin, target.id, [ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_OPERATIONS_MANAGER]
    ).json()

    detail = admin.get(f"/api/v1/admin/users/{target.id}").json()
    listed = next(
        u for u in admin.get("/api/v1/admin/users?q=bulk.consistent").json()
        if u["id"] == str(target.id)
    )

    fields = ["id", "email", "display_name", "is_portal_admin", "is_active",
              "is_protected", "roles", "direct_permission_keys", "access_basis"]
    assert {k: put_body[k] for k in fields} == {k: detail[k] for k in fields}
    assert {k: put_body[k] for k in fields} == {k: listed[k] for k in fields}


def test_get_user_detail_populates_roles_access_basis_direct_grants(client_factory, seeded):
    """get_user_detail previously left access_basis / direct_permission_keys at
    [] - the shared serializer now fills them (needed for the reconcile re-read)."""
    db = _seeded_db(seeded)
    target = _add_user(db, email="detail.populated@acme.example")
    admin = client_factory("admin")
    _put_roles(admin, target.id, [ROLE_PORTAL_CONTENT_EDITOR])

    detail = admin.get(f"/api/v1/admin/users/{target.id}").json()
    assert detail["roles"] == [ROLE_PORTAL_CONTENT_EDITOR]
    assert "baseline" in detail["access_basis"]
    assert f"role:{ROLE_PORTAL_CONTENT_EDITOR}" in detail["access_basis"]
    assert detail["direct_permission_keys"] == []
    # detail-only fields still present
    assert "relationships" in detail and "derived_grants" in detail


def test_put_roles_response_keeps_the_effective_portal_admin_union(client_factory, seeded):
    """A legacy is_portal_admin-flag user (no user_roles row) still shows
    portal_administrator in `roles` via _effective_role_keys - the PUT response
    must agree with the list, not diverge on active_role_keys_for_user only."""
    db = _seeded_db(seeded)
    flag_admin = _add_user(db, email="flag.only.admin@dijitalteam.example", is_admin=True)
    admin = client_factory("admin")

    # change an unrelated assignable role; portal_administrator comes only from
    # the boolean, so the response must still list it.
    body = _put_roles(admin, flag_admin.id, [ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_ADMINISTRATOR]).json()
    assert ROLE_PORTAL_ADMINISTRATOR in body["roles"]
    assert body["is_portal_admin"] is True
