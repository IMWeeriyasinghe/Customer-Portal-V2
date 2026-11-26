"""
Audit retention - Phase 7 (policy + hot-path only).

Config read/update (Portal-Administrator-gated, audited); the read-only
projection never mutates a row; retention_class() maps actions to the right
window; scrub_details() keeps a token/DOB out of a persisted audit row.
"""
from datetime import UTC, datetime, timedelta

import pytest

from app.models.audit import AuditEvent
from app.services.audit import record_audit_event, scrub_details
from app.services.audit_retention import (
    RETENTION_CLASS_ADMIN,
    RETENTION_CLASS_AUTH,
    RETENTION_CLASS_OPERATIONAL,
    plan_retention_sweep,
    retention_class,
)


@pytest.mark.parametrize(
    "action,expected",
    [
        ("auth.session_started", RETENTION_CLASS_AUTH),
        ("auth.login_failed", RETENTION_CLASS_AUTH),
        ("view_as.start", RETENTION_CLASS_AUTH),
        ("sync_run.trigger", RETENTION_CLASS_OPERATIONAL),
        ("derived_access.verify", RETENTION_CLASS_OPERATIONAL),
        ("role.granted", RETENTION_CLASS_ADMIN),
        ("permission.revoked", RETENTION_CLASS_ADMIN),
        ("user.portal_admin_granted", RETENTION_CLASS_ADMIN),
        ("some.unclassified_action", RETENTION_CLASS_ADMIN),  # deny-by-default -> most conservative
    ],
)
def test_retention_class_mapping(action, expected):
    assert retention_class(action) == expected


def test_scrub_details_redacts_sensitive_keys():
    out = scrub_details(
        {
            "access_token": "eyJ...",
            "reason": "granted for cover",
            "nested": {"client_secret": "s3cr3t", "count": 3},
            "date_of_birth": "1990-01-01",
            "list": [{"authorization": "Bearer x"}, {"ok": 1}],
        }
    )
    assert out["access_token"] == "[redacted]"
    assert out["reason"] == "granted for cover"
    assert out["nested"] == {"client_secret": "[redacted]", "count": 3}
    assert out["date_of_birth"] == "[redacted]"
    assert out["list"] == [{"authorization": "[redacted]"}, {"ok": 1}]


def test_record_audit_event_persists_scrubbed_details(db_session):
    from app.models import User

    u = User(entra_object_id="r-oid", email="r@x.example", email_normalized="r@x.example", display_name="R")
    db_session.add(u)
    db_session.commit()

    ev = record_audit_event(
        db_session,
        actor_user_id=u.id,
        action="role.granted",
        correlation_id=str(u.id),
        details={"role": "org_wide_viewer", "api_key": "leak-me"},
    )
    db_session.refresh(ev)
    assert ev.details == {"role": "org_wide_viewer", "api_key": "[redacted]"}


def test_get_and_update_config_is_portal_admin_gated_and_audited(seeded, client_factory):

    from app.repositories.rbac import seed_rbac_catalogue

    db = seeded["db"]
    seed_rbac_catalogue(db)

    # default config
    got = client_factory("admin").get("/api/v1/admin/audit-retention-config")
    assert got.status_code == 200
    assert got.json()["auth_hot_days"] == 365
    assert got.json()["admin_hot_days"] == 365
    assert got.json()["operational_hot_days"] == 180

    # a plain access.manage holder who is NOT a Portal Administrator cannot write.
    # (grant access.manage directly to a non-admin user)
    delegate = seeded["users"]["client_user_a"]
    client_factory("admin").post(
        f"/api/v1/admin/users/{delegate.id}/permissions",
        json={"permission_key": "access.manage", "reason": "helper"},
    )
    # ...also needs security_audit.view just to *read*; give it so the 403 is
    # clearly about the WRITE guard, not the read gate.
    client_factory("admin").post(
        f"/api/v1/admin/users/{delegate.id}/permissions",
        json={"permission_key": "security_audit.view", "reason": "helper"},
    )
    blocked = client_factory("client_user_a").put(
        "/api/v1/admin/audit-retention-config", json={"auth_hot_days": 90}
    )
    assert blocked.status_code == 403

    # Portal Admin can update; it is audited before/after.
    upd = client_factory("admin").put(
        "/api/v1/admin/audit-retention-config",
        json={"auth_hot_days": 400, "cold_enabled": True, "archive_destination": "blob://audit-cold"},
    )
    assert upd.status_code == 200
    body = upd.json()
    assert body["auth_hot_days"] == 400
    assert body["cold_enabled"] is True
    assert body["archive_destination"] == "blob://audit-cold"
    assert body["updated_by_label"]

    ev = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "audit_retention.config_updated")
        .one()
    )
    assert ev.details["before"]["auth_hot_days"] == 365
    assert ev.details["after"]["auth_hot_days"] == 400


def test_update_rejects_out_of_range_days(seeded, client_factory):
    from app.repositories.rbac import seed_rbac_catalogue

    seed_rbac_catalogue(seeded["db"])
    r = client_factory("admin").put(
        "/api/v1/admin/audit-retention-config", json={"admin_hot_days": 10}
    )
    assert r.status_code == 422


def test_projection_is_read_only_and_buckets_by_class(seeded, client_factory):
    db = seeded["db"]
    admin = seeded["users"]["admin"]
    old = datetime.now(UTC) - timedelta(days=800)
    db.add_all(
        [
            AuditEvent(
                actor_user_id=admin.id, action="auth.session_started", correlation_id="c",
                target_type="user_session", target_id="s", details={}, created_at=old,
            ),
            AuditEvent(
                actor_user_id=admin.id, action="role.granted", correlation_id="c",
                target_type="user", target_id="u", details={}, created_at=old,
            ),
            AuditEvent(
                actor_user_id=admin.id, action="sync_run.trigger", correlation_id="c",
                target_type="sync_run", target_id="r", details={}, created_at=old,
            ),
        ]
    )
    db.commit()
    before_count = db.query(AuditEvent).count()

    body = client_factory("admin").get("/api/v1/admin/audit-retention-projection").json()
    assert body["by_class"]["auth"]["rows_past_hot_window"] >= 1
    assert body["by_class"]["admin"]["rows_past_hot_window"] >= 1
    assert body["by_class"]["operational"]["rows_past_hot_window"] >= 1
    assert "No rows are archived or deleted" in body["note"]

    # nothing was mutated or deleted
    assert db.query(AuditEvent).count() == before_count


def test_projection_helper_direct(db_session):
    from app.models import User

    u = User(entra_object_id="p-oid", email="p@x.example", email_normalized="p@x.example", display_name="P")
    db_session.add(u)
    db_session.commit()
    db_session.add(
        AuditEvent(
            actor_user_id=u.id, action="role.granted", correlation_id="c", target_type="user",
            target_id="u", details={}, created_at=datetime.now(UTC) - timedelta(days=5),
        )
    )
    db_session.commit()
    plan = plan_retention_sweep(db_session)
    # a 5-day-old row is well inside every hot window
    assert plan.by_class["admin"]["rows_past_hot_window"] == 0
    assert plan.total_rows == 1
