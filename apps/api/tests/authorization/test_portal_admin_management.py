"""
PATCH /api/v1/admin/users/{id}/portal-admin - promote / demote a Portal
Administrator, with backend-enforced safety rules:

  * protected system owner cannot be demoted or deactivated (403)
  * an admin cannot remove their own admin access in-session (403)
  * the last active admin cannot be demoted (409 - a state conflict)
  * only an active user can be promoted (400)
  * an unknown user id is 404
  * the role change and its audit row are atomic (a failed audit insert
    rolls the role change back with it)
  * every change is audited

Also covers is_protected surfacing on the users list/detail, and the
dialect-safety regression for the live Dev 500 this file's tests exist to
catch: SQLAlchemy's `.is_(True)` renders `IS 1` on the mssql dialect,
which is invalid T-SQL (SQL Server's IS only accepts NULL) - the last-
active-admin count query must use `== true()` instead, exactly like every
other boolean comparison in this codebase.
"""

import uuid

from sqlalchemy import true
from sqlalchemy.dialects import mssql

from app.api.v1 import admin as admin_router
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
    owner = _add_user(db, email=PROTECTED_OWNER_EMAIL_NORMALIZED, is_admin=True, is_protected=True)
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


def test_cannot_deactivate_the_last_admin_when_they_are_role_only_not_boolean(client_factory, seeded):
    """
    v2.10.0 (approved plan Part 4/§12) regression: the last-admin guard on
    PATCH /users/{id}/active must be union-aware at the OUTER gate too, not
    just inside count_other_active_full_admins. A user can be a "full
    admin" via the portal_administrator ROLE alone, with the legacy
    is_portal_admin boolean never set (granted directly via
    POST/PUT /users/{id}/roles rather than promoted through the
    boolean-only /portal-admin endpoint) - deactivating that person must
    be blocked exactly like deactivating a boolean-only last admin is.
    """
    from app.models.rbac import ROLE_PORTAL_ADMINISTRATOR
    from app.repositories.rbac import grant_permission, grant_role, seed_rbac_catalogue

    db = seeded["db"]
    seed_rbac_catalogue(db)

    # The only full admin in this scenario is role-only: is_portal_admin
    # stays False the whole time.
    role_only_admin = _add_user(db, email="role.only.admin@dijitalteam.example", is_admin=False)
    grant_role(
        db, user_id=role_only_admin.id, role_key=ROLE_PORTAL_ADMINISTRATOR, granted_by_user_id=role_only_admin.id
    )
    # The seeded "admin" persona (boolean-based) is deactivated first so
    # the role-only admin above is genuinely the LAST full admin - direct
    # DB setup, not through the endpoint (irrelevant to what's under test).
    seeded["users"]["admin"].is_active = False
    db.commit()

    # A separate, non-admin actor holding only access_users.manage attempts
    # the deactivation - access_users.manage alone is sufficient to REACH
    # this endpoint (it is not Portal-Administrator-gated), which is
    # exactly the gap this guard exists to close.
    operator = _add_user(db, email="ops.operator@dijitalteam.example", is_admin=False)
    grant_permission(
        db,
        user_id=operator.id,
        permission_key="access_users.manage",
        granted_by_user_id=operator.id,
        reason="test setup",
    )
    db.commit()
    seeded["users"]["ops_operator"] = operator
    ops = client_factory("ops_operator")

    resp = ops.patch(f"/api/v1/admin/users/{role_only_admin.id}/active", json={"is_active": False})
    assert resp.status_code == 409
    assert "at least one active portal administrator" in resp.json()["detail"].lower()
    db.refresh(role_only_admin)
    assert role_only_admin.is_active is True


def test_admin_cannot_remove_their_own_admin_access(client_factory, seeded):
    db = seeded["db"]
    _add_user(db, email="another.admin@dijitalteam.example", is_admin=True)  # so it's not the last-admin guard
    admin_user = seeded["users"]["admin"]
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{admin_user.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 403
    assert "your own" in resp.json()["detail"].lower()


def test_an_inactive_actor_is_blocked_before_reaching_the_last_admin_check(client_factory, seeded):
    """
    Since PR 3 (RBAC enforcement), require_permission checks the caller's
    permission set via compute_permissions, which returns an empty set for
    an inactive user - so an actor whose own admin status was concurrently
    revoked (a race between authentication and this request) is now denied
    with 403 at the permission gate itself, before ever reaching the
    handler's last-active-admin 409 logic. This is a genuine tightening,
    not a regression: the OLD require_portal_admin never checked is_active
    at all (relying entirely on get_current_user's upstream 401, which this
    test deliberately bypasses via client_factory to isolate the handler's
    own defensive count logic - see the module docstring). The count
    logic's SQL correctness itself is independently covered by
    test_last_admin_count_filter_compiles_to_valid_mssql_syntax below,
    which is unaffected by this change.
    """
    db = seeded["db"]
    lone = _add_user(db, email="lone.admin@dijitalteam.example", is_admin=True)
    seeded["users"]["admin"].is_active = False
    db.commit()
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{lone.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 403
    db.refresh(lone)
    assert lone.is_portal_admin is True  # never reached, so never changed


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
    grants = (
        db.query(AuditEvent)
        .filter(AuditEvent.target_id == str(target.id), AuditEvent.action == "user.portal_admin_granted")
        .count()
    )
    assert grants == 1


# ---------------------------------------------------------------------------
# Regression: live Dev 500 on PATCH .../portal-admin (removing admin access)
# ---------------------------------------------------------------------------


def test_no_is_true_or_is_false_boolean_filters_in_admin_py():
    """
    Static guard for the exact root cause of the live Dev 500: SQLAlchemy's
    `Column.is_(True)` / `.is_(False)` renders `IS 1` / `IS 0` on the mssql
    dialect - invalid T-SQL (SQL Server's IS only accepts NULL) - and Azure
    SQL rejected it outright: "Incorrect syntax near '1'. Statement(s)
    could not be prepared." Confirmed live by running the exact endpoint
    against the real Dev database. Every boolean filter in this module
    must use `== true()` (the pattern used everywhere else in this
    codebase) instead - a source scan catches a reintroduction anywhere in
    this file, not only in the one query that broke.
    """
    import ast
    import inspect
    import textwrap

    source = inspect.getsource(admin_router)
    tree = ast.parse(textwrap.dedent(source))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "is_":
            arg = node.args[0] if node.args else None
            is_bool_literal = isinstance(arg, ast.Constant) and isinstance(arg.value, bool)
            assert not is_bool_literal, (
                f"Found .is_({arg.value if isinstance(arg, ast.Constant) else '?'}) at line "
                f"{node.lineno} - renders invalid 'IS 1'/'IS 0' T-SQL on mssql; use == true()/== false()."
            )


def test_last_admin_count_filter_compiles_to_valid_mssql_syntax():
    """
    The exact filter shape patch_user_portal_admin now uses, compiled for
    the mssql dialect - proves it renders `= 1`, never the invalid `IS 1`
    that broke this endpoint live on Azure SQL.
    """
    from sqlalchemy import select

    query = select(User).where(User.is_portal_admin == true(), User.is_active == true())
    compiled = str(query.compile(dialect=mssql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "IS 1" not in compiled
    assert "IS 0" not in compiled
    assert "= 1" in compiled


def test_removing_portal_admin_access_succeeds_when_another_admin_remains(client_factory, seeded):
    """
    End-to-end proof the live Dev report is fixed: demoting a normal
    Portal Admin (a stand-in for Aslam Marikkar) while another active
    admin remains now returns 200, flips is_portal_admin, leaves the
    account active, and is audited - not the 500 reported live.
    """
    db = seeded["db"]
    target = _add_user(db, email="aslam.marikkar@dijitalteam.example", is_admin=True)
    _add_user(db, email="second.admin@dijitalteam.example", is_admin=True)
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": False})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_portal_admin"] is False
    assert body["is_active"] is True

    db.refresh(target)
    assert target.is_portal_admin is False
    assert target.is_active is True

    event = (
        db.query(AuditEvent)
        .filter(AuditEvent.target_id == str(target.id), AuditEvent.action == "user.portal_admin_revoked")
        .one()
    )
    assert event.details == {"is_portal_admin": False}


# ---------------------------------------------------------------------------
# Atomicity: role change + audit row land, or roll back, together
# ---------------------------------------------------------------------------


def test_portal_admin_change_rolls_back_if_the_audit_insert_fails(client_factory, seeded, monkeypatch):
    db = seeded["db"]
    target = _add_user(db, email="rollback.case@acme.example")
    _add_user(db, email="third.admin@dijitalteam.example", is_admin=True)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated audit-insert failure")

    monkeypatch.setattr(admin_router, "record_audit_event", _boom)
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert resp.status_code == 500  # a genuine, unexpected failure - not silently swallowed

    db.refresh(target)
    assert target.is_portal_admin is False  # never landed without its audit row
    assert db.query(AuditEvent).filter(AuditEvent.target_id == str(target.id)).count() == 0


def test_active_state_change_rolls_back_if_the_audit_insert_fails(client_factory, seeded, monkeypatch):
    db = seeded["db"]
    target = _add_user(db, email="rollback.active@acme.example")

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated audit-insert failure")

    monkeypatch.setattr(admin_router, "record_audit_event", _boom)
    admin = client_factory("admin")

    resp = admin.patch(f"/api/v1/admin/users/{target.id}/active", json={"is_active": False})
    assert resp.status_code == 500

    db.refresh(target)
    assert target.is_active is True  # never landed without its audit row
    assert db.query(AuditEvent).filter(AuditEvent.target_id == str(target.id)).count() == 0
