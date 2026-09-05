"""
GET /api/v1/admin/audit-events (security_audit.view only, unfiltered) and
GET /api/v1/admin/audit-timeline (operational_audit.view OR
security_audit.view, filtered for the former) - architecture plan §7.
"""
from datetime import UTC, datetime

from app.models.audit import AuditEvent
from app.models.rbac import ROLE_PORTAL_OPERATIONS_MANAGER
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue
from app.services.audit_classification import OPERATIONAL_AUDIT_ACTIONS, audit_action_class

from .test_role_management import _add_user


def _grant_ops_manager(db, user):
    role = get_role_by_key(db, ROLE_PORTAL_OPERATIONS_MANAGER)
    from app.models.rbac import UserRole

    db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
    db.commit()


def _add_audit_event(db, *, actor_id, action, target_type="user", target_id=None, details=None):
    db.add(
        AuditEvent(
            actor_user_id=actor_id,
            action=action,
            correlation_id=str(actor_id),
            target_type=target_type,
            target_id=target_id or str(actor_id),
            details=details or {},
        )
    )
    db.commit()


def test_audit_action_class_classifies_the_operational_allowlist():
    assert audit_action_class("sync_run.trigger") == "operational"
    assert audit_action_class("derived_access.verify") == "operational"
    assert audit_action_class("derived_access_config.reconcile_all") == "operational"


def test_audit_action_class_defaults_everything_else_to_security():
    assert audit_action_class("view_as.start") == "security"
    assert audit_action_class("user.portal_admin_granted") == "security"
    assert audit_action_class("identity.email_updated") == "security"
    assert audit_action_class("employee.purge") == "security"
    # Derived-access CONFIGURATION/emergency events are deliberately security,
    # even though they're derived-access-adjacent (confirmed decision).
    assert audit_action_class("derived_access_config.activate") == "security"
    assert audit_action_class("derived_access_config.pause") == "security"
    assert audit_action_class("derived_access_config.emergency_rollback") == "security"
    assert audit_action_class("derived_access_config.auto_maintenance_enabled") == "security"
    assert audit_action_class("derived_access_config.auto_maintenance_disabled") == "security"


def test_deny_by_default_an_unmapped_action_is_security():
    assert audit_action_class("some_brand_new_action.never_seen_before") == "security"


def test_audit_events_endpoint_requires_security_audit_view_not_operational(client_factory, seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    ops_user = _add_user(db, email="ops.manager@dijitalteam.example")
    _grant_ops_manager(db, ops_user)
    seeded["users"]["ops_manager"] = ops_user
    client = client_factory("ops_manager")

    resp = client.get("/api/v1/admin/audit-events")
    assert resp.status_code == 403


def test_audit_timeline_operational_only_caller_sees_only_operational_actions(client_factory, seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    ops_user = _add_user(db, email="ops.manager@dijitalteam.example")
    _grant_ops_manager(db, ops_user)
    seeded["users"]["ops_manager"] = ops_user

    _add_audit_event(db, actor_id=ops_user.id, action="sync_run.trigger", target_type="sync_run")
    _add_audit_event(db, actor_id=ops_user.id, action="view_as.start", details={"reason": "checking something"})
    _add_audit_event(db, actor_id=ops_user.id, action="user.portal_admin_granted")

    client = client_factory("ops_manager")
    resp = client.get("/api/v1/admin/audit-timeline")
    assert resp.status_code == 200
    actions_seen = {e["action_label"] for e in resp.json()["entries"]}
    # sync_run.trigger's humanized label - confirm the operational event IS present
    assert any("synchronization" in a.lower() for a in actions_seen)
    # Neither security-classified event's target/detail content leaked in -
    # check via correlation_id count instead, since action_label doesn't
    # expose the raw action string directly.
    ids = {e["id"] for e in resp.json()["entries"]}
    all_events = db.query(AuditEvent).filter(AuditEvent.actor_user_id == ops_user.id).all()
    security_ids = {f"audit:{e.id}" for e in all_events if audit_action_class(e.action) == "security"}
    assert not (security_ids & ids)


def test_audit_timeline_security_audit_view_holder_sees_everything(client_factory, seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    _add_audit_event(db, actor_id=seeded["users"]["admin"].id, action="sync_run.trigger", target_type="sync_run")
    _add_audit_event(db, actor_id=seeded["users"]["admin"].id, action="view_as.start", details={"reason": "x"})

    admin = client_factory("admin")
    resp = admin.get("/api/v1/admin/audit-timeline")
    assert resp.status_code == 200
    assert len(resp.json()) >= 2


def test_operational_audit_actions_constant_matches_the_classifier():
    for action in OPERATIONAL_AUDIT_ACTIONS:
        assert audit_action_class(action) == "operational"
