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
