"""
PATCH /api/v1/admin/users/{id}/portal-admin - promote / demote a Portal
Administrator, with backend-enforced safety rules:

  * protected system owner cannot be demoted or deactivated (403)
  * an admin cannot remove their own admin access in-session (403)
  * the last active admin cannot be demoted (403)
  * only an active user can be promoted (400)
  * every change is audited

Also covers is_protected surfacing on the users list/detail.
"""
import uuid

from app.core.protected_admin import PROTECTED_OWNER_EMAIL_NORMALIZED
from app.models.audit import AuditEvent
from app.models.user import User


def _add_user(db, *, email, is_admin=False, is_active=True, is_protected=False):
    u = User(
        entra_object_id=f"oid-{uuid.uuid4().hex[:12]}",
        email=email,
        email_normalized=email.lower(),
        display_name=email.split("@")[0],
        is_portal_admin=is_admin,
        is_active=is_active,
        is_protected=is_protected,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def test_promote_and_demote_a_normal_user_is_audited(client_factory, seeded):
    db = seeded["db"]
    target = _add_user(db, email="normal.user@acme.example")
    # A second admin so demote never trips the last-admin guard.
    _add_user(db, email="second.admin@dijitalteam.example", is_admin=True)
    admin = client_factory("admin")

    promoted = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert promoted.status_code == 200
    assert promoted.json()["is_portal_admin"] is True
    assert promoted.json()["is_protected"] is False
    db.refresh(target)
    assert target.is_portal_admin is True

    demoted = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": False})
    assert demoted.status_code == 200
    assert demoted.json()["is_portal_admin"] is False
    db.refresh(target)
    assert target.is_portal_admin is False

    actions = {e.action for e in db.query(AuditEvent).filter(AuditEvent.target_id == str(target.id)).all()}
    assert {"user.portal_admin_granted", "user.portal_admin_revoked"} <= actions


def test_endpoint_requires_portal_admin(client_factory, seeded):
    target = _add_user(seeded["db"], email="x@acme.example")
    non_admin = client_factory("client_user_a")
    resp = non_admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert resp.status_code == 403


def test_unknown_user_is_404(client_factory):
    admin = client_factory("admin")
    resp = admin.patch(f"/api/v1/admin/users/{uuid.uuid4()}/portal-admin", json={"is_portal_admin": True})
    assert resp.status_code == 404


def test_cannot_demote_the_protected_owner(client_factory, seeded):
    db = seeded["db"]
    owner = _add_user(
        db, email=PROTECTED_OWNER_EMAIL_NORMALIZED, is_admin=True, is_protected=True
    )
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{owner.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 403
    assert "protected" in resp.json()["detail"].lower()
    db.refresh(owner)
    assert owner.is_portal_admin is True


def test_protected_owner_by_email_alone_is_still_protected(client_factory, seeded):
    """is_protected column not set, but the normalised email matches the
    known system owner - protection must still hold (defence in depth)."""
    db = seeded["db"]
    owner = _add_user(db, email=PROTECTED_OWNER_EMAIL_NORMALIZED, is_admin=True, is_protected=False)
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{owner.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 403
    listed = admin.get("/api/v1/admin/users").json()
    assert any(u["id"] == str(owner.id) and u["is_protected"] is True for u in listed)


def test_cannot_deactivate_the_protected_owner(client_factory, seeded):
    db = seeded["db"]
    owner = _add_user(db, email=PROTECTED_OWNER_EMAIL_NORMALIZED, is_admin=True, is_protected=True)
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{owner.id}/active", json={"is_active": False})
    assert resp.status_code == 403
    db.refresh(owner)
    assert owner.is_active is True


def test_admin_cannot_remove_their_own_admin_access(client_factory, seeded):
    db = seeded["db"]
    _add_user(db, email="another.admin@dijitalteam.example", is_admin=True)  # so it's not the last-admin guard
    admin_user = seeded["users"]["admin"]
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{admin_user.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 403
    assert "your own" in resp.json()["detail"].lower()


def test_cannot_demote_the_last_active_admin(client_factory, seeded):
    """The system must never be left with zero active Portal Admins.
    Setup: `lone` is the only *active* admin; the acting seed admin is
    inactive (still allowed to call in tests). Demoting `lone` would
    leave no active admin -> 403."""
    db = seeded["db"]
    lone = _add_user(db, email="lone.admin@dijitalteam.example", is_admin=True)
    seeded["users"]["admin"].is_active = False
    db.commit()
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{lone.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 403
    assert "at least one active portal administrator" in resp.json()["detail"].lower()
    db.refresh(lone)
    assert lone.is_portal_admin is True


def test_cannot_promote_an_inactive_user(client_factory, seeded):
    db = seeded["db"]
    target = _add_user(db, email="dormant@acme.example", is_active=False)
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert resp.status_code == 400
    assert "active" in resp.json()["detail"].lower()


def test_users_list_and_detail_surface_is_protected(client_factory, seeded):
    db = seeded["db"]
    owner = _add_user(db, email=PROTECTED_OWNER_EMAIL_NORMALIZED, is_admin=True, is_protected=True)
    normal = _add_user(db, email="plain@acme.example")
    admin = client_factory("admin")

    listed = {u["id"]: u for u in admin.get("/api/v1/admin/users").json()}
    assert listed[str(owner.id)]["is_protected"] is True
    assert listed[str(normal.id)]["is_protected"] is False

    detail = admin.get(f"/api/v1/admin/users/{owner.id}").json()
    assert detail["is_protected"] is True


def test_promote_is_idempotent(client_factory, seeded):
    db = seeded["db"]
    target = _add_user(db, email="idem@acme.example")
    _add_user(db, email="peer.admin@dijitalteam.example", is_admin=True)
    admin = client_factory("admin")

    r1 = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    r2 = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert r1.status_code == r2.status_code == 200
    assert r2.json()["is_portal_admin"] is True
    # No duplicate grant audit for the no-op second call.
    grants = db.query(AuditEvent).filter(
        AuditEvent.target_id == str(target.id), AuditEvent.action == "user.portal_admin_granted"
    ).count()
    assert grants == 1
