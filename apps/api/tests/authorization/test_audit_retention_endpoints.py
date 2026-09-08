"""
HTTP surface for the retention job + legal holds:
  POST   /admin/audit-retention/run       (dry-run any security_audit.view holder; live = Portal Admin)
  GET    /admin/audit-holds
  POST   /admin/audit-holds               (Portal Admin, audited)
  DELETE /admin/audit-holds/{id}          (release, Portal Admin, audited)
"""
from datetime import UTC, datetime, timedelta

import pytest

from app.models.audit import AuditEvent
from app.repositories.rbac import seed_rbac_catalogue


@pytest.fixture()
def rbac(seeded):
    seed_rbac_catalogue(seeded["db"])
    return seeded


def _seed_old_events(db, actor_id, n):
    ts = datetime.now(UTC) - timedelta(days=3000)
    for i in range(n):
        db.add(AuditEvent(actor_user_id=actor_id, action="role.granted", correlation_id=f"c{i}",
                          target_type="user", target_id="t", details={}, created_at=ts))
    db.commit()


def test_dry_run_is_available_to_a_security_audit_viewer_and_touches_nothing(rbac, client_factory):
    db = rbac["db"]
    _seed_old_events(db, rbac["users"]["admin"].id, 4)
    before = db.query(AuditEvent).count()
    r = client_factory("admin").post("/api/v1/admin/audit-retention/run", json={"dry_run": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["dry_run"] is True
    assert body["candidates_considered"] == 4
    assert body["purged_count"] == 0
    assert db.query(AuditEvent).filter(AuditEvent.action == "role.granted").count() == 4
    assert db.query(AuditEvent).count() == before + 1  # the dry_run audit row


def test_live_run_refused_when_disabled_but_still_200_with_reason(rbac, client_factory):
    _seed_old_events(rbac["db"], rbac["users"]["admin"].id, 2)
    r = client_factory("admin").post("/api/v1/admin/audit-retention/run", json={"dry_run": False})
    assert r.status_code == 200
    assert r.json()["purged_count"] == 0
    assert r.json()["refused_reason"]


def test_run_requires_security_audit_view(rbac, client_factory):
    # a plain client user holds no Management permission
    body = {"dry_run": True}
    r = client_factory("client_user_a").post("/api/v1/admin/audit-retention/run", json=body)
    assert r.status_code == 403
    r2 = client_factory(None).post("/api/v1/admin/audit-retention/run", json=body)
    assert r2.status_code == 401


def test_hold_lifecycle_is_portal_admin_gated_and_audited(rbac, client_factory):
    db = rbac["db"]
    c = client_factory("admin")

    created = c.post(
        "/api/v1/admin/audit-holds",
        json={"scope_kind": "action", "scope_value": "role.granted", "reason": "litigation X"},
    )
    assert created.status_code == 201, created.text
    hid = created.json()["id"]
    assert created.json()["active"] is True
    assert created.json()["placed_by_label"]

    listing = c.get("/api/v1/admin/audit-holds").json()
    assert any(h["id"] == hid for h in listing)

    released = c.delete(f"/api/v1/admin/audit-holds/{hid}")
    assert released.status_code == 200
    assert released.json()["active"] is False

    actions = {
        e.action
        for e in db.query(AuditEvent).filter(AuditEvent.action.in_(("audit_hold.placed", "audit_hold.released")))
    }
    assert actions == {"audit_hold.placed", "audit_hold.released"}


def test_hold_create_validates_scope(rbac, client_factory):
    c = client_factory("admin")
    assert c.post("/api/v1/admin/audit-holds", json={"scope_kind": "bogus", "reason": "x"}).status_code == 400
    # scope_value required unless 'all'
    assert c.post(
        "/api/v1/admin/audit-holds", json={"scope_kind": "actor", "scope_value": "", "reason": "x"}
    ).status_code == 400
    assert c.post(
        "/api/v1/admin/audit-holds", json={"scope_kind": "all", "reason": "freeze"}
    ).status_code == 201


def test_config_exposes_cold_windows_and_job_state(rbac, client_factory):
    body = client_factory("admin").get("/api/v1/admin/audit-retention-config").json()
    assert body["auth_cold_days"] == 365
    assert body["admin_cold_days"] == 2190
    assert body["job_enabled"] is False
    assert "archive_adapter_configured" in body
