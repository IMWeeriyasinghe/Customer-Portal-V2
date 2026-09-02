"""
GET /api/v1/admin/audit-timeline - the read-only, derived merge of real
AuditEvent rows and synthesized entries for scheduled-only SyncRun rows
(app/api/v1/admin.py's list_audit_timeline). Uses the same client_factory/
seeded fixtures as tests/authorization/test_admin_relationships.py.
"""
import uuid
from datetime import UTC, datetime, timedelta

from app.models.sync import SOURCE_MANUAL, SOURCE_SCHEDULED, SyncRun


def _add_scheduled_run(db, **overrides) -> SyncRun:
    started_at = overrides.pop("started_at", datetime.now(UTC) - timedelta(minutes=5))
    run = SyncRun(
        correlation_id=overrides.pop("correlation_id", f"corr-{uuid.uuid4()}"),
        status=overrides.pop("status", "SUCCESS"),
        mode=overrides.pop("mode", "LIVE"),
        source=SOURCE_SCHEDULED,
        started_at=started_at,
        completed_at=overrides.pop("completed_at", datetime.now(UTC)),
        step_results=overrides.pop("step_results", {}),
        sanitized_error=overrides.pop("sanitized_error", ""),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def test_non_admin_gets_403_from_audit_timeline(client_factory):
    non_admin = client_factory("client_user_a")
    assert non_admin.get("/api/v1/admin/audit-timeline").status_code == 403


def test_admin_can_read_audit_timeline(client_factory):
    admin = client_factory("admin")
    response = admin.get("/api/v1/admin/audit-timeline")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_scheduled_sync_run_appears_as_a_system_entry(client_factory, seeded):
    _add_scheduled_run(seeded["db"])

    admin = client_factory("admin")
    entries = admin.get("/api/v1/admin/audit-timeline").json()

    scheduled_entries = [e for e in entries if e["source"] == "scheduled"]
    assert len(scheduled_entries) == 1
    entry = scheduled_entries[0]
    assert entry["actor_type"] == "system"
    assert entry["actor_label"] == "System — BambooHR Scheduler"
    assert entry["status"] == "SUCCESS"
    assert entry["action_label"] == "BambooHR scheduled synchronization completed"
    assert entry["duration_seconds"] is not None
    assert entry["duration_seconds"] >= 0


def test_scheduled_sync_run_states_render_correctly(client_factory, seeded):
    _add_scheduled_run(seeded["db"], status="SUCCESS", correlation_id="corr-success")
    _add_scheduled_run(
        seeded["db"], status="FAILED", correlation_id="corr-failed", sanitized_error="connection reset"
    )
    running = SyncRun(
        correlation_id="corr-running",
        status="RUNNING",
        mode="LIVE",
        source=SOURCE_SCHEDULED,
        started_at=datetime.now(UTC),
        completed_at=None,
        step_results={},
        sanitized_error="",
    )
    seeded["db"].add(running)
    seeded["db"].commit()

    admin = client_factory("admin")
    entries = admin.get("/api/v1/admin/audit-timeline").json()
    by_correlation = {e["correlation_id"]: e for e in entries}

    success_entry = by_correlation["corr-success"]
    assert success_entry["status"] == "SUCCESS"
    assert success_entry["action_label"] == "BambooHR scheduled synchronization completed"

    failed_entry = by_correlation["corr-failed"]
    assert failed_entry["status"] == "FAILED"
    assert failed_entry["action_label"] == "BambooHR scheduled synchronization failed"
    assert failed_entry["details"]["sanitized_error"] == "connection reset"

    running_entry = by_correlation["corr-running"]
    assert running_entry["status"] == "RUNNING"
    assert running_entry["action_label"] == "BambooHR scheduled synchronization started"
    assert running_entry["duration_seconds"] is None


def test_manual_sync_appears_once_via_its_real_audit_event_not_duplicated(client_factory, seeded, monkeypatch):
    """
    A manual sync's real AuditEvent (sync_run.trigger, recorded by
    trigger_sync_run) must appear with the real user's actor_label, and
    must NOT also produce a second, synthesized entry from its own
    SyncRun row - the merge query only pulls SOURCE_SCHEDULED SyncRun
    rows, so a manual SyncRun should never be visible as a "sync:" id.
    """
    import app.api.v1.admin as admin_module
    from app.core.config import Settings
    from app.main import app
    from app.services.sync.orchestrator import SyncInput

    configured = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
        enable_bamboo_sync_writes=True,
    )
    app.dependency_overrides[admin_module.get_settings] = lambda: configured

    class _FakeClient:
        def __init__(self, **kwargs):
            pass

        def close(self):
            pass

    monkeypatch.setattr(admin_module, "BambooHRClient", _FakeClient)
    monkeypatch.setattr(
        admin_module,
        "build_sync_input",
        lambda client, db: (
            SyncInput(client_rows=[{"name": "Brand New Client", "source_key": "brand-new-client"}]),
            object(),
        ),
    )

    admin = client_factory("admin")
    trigger_response = admin.post("/api/v1/admin/sync-runs", json={"dry_run": False})
    assert trigger_response.status_code == 201
    run_id = trigger_response.json()["id"]

    manual_runs = seeded["db"].query(SyncRun).filter(SyncRun.source == SOURCE_MANUAL).all()
    assert len(manual_runs) == 1

    entries = admin.get("/api/v1/admin/audit-timeline").json()

    # Exactly one entry for this run - the real audit-event entry - never
    # a second, synthesized "sync:<run_id>" entry too.
    assert not any(e["id"] == f"sync:{run_id}" for e in entries)
    matching = [e for e in entries if e.get("run_id") == run_id]
    assert len(matching) == 1

    entry = matching[0]
    assert entry["id"].startswith("audit:")
    assert entry["actor_type"] == "user"
    assert entry["actor_label"] == "admin@example.com"
    assert entry["source"] == "manual"


def test_audit_timeline_surfaces_only_the_already_sanitized_error_text(client_factory, seeded):
    """
    sanitized_error is already scrubbed by sanitize_bamboo_error before it
    ever reaches the SyncRun row - the audit-timeline endpoint must
    surface exactly that stored (already-safe) text and nothing more, no
    raw payload fields beyond details.sanitized_error.
    """
    already_sanitized = "BambooHR request failed: connectivity error (api key redacted)"
    _add_scheduled_run(seeded["db"], status="FAILED", sanitized_error=already_sanitized)

    admin = client_factory("admin")
    entries = admin.get("/api/v1/admin/audit-timeline").json()
    failed_entry = next(e for e in entries if e["status"] == "FAILED")

    assert failed_entry["details"] == {"sanitized_error": already_sanitized}
    assert set(failed_entry["details"].keys()) == {"sanitized_error"}


def test_audit_events_target_label_resolves_a_user_target_to_a_name(client_factory, seeded):
    """
    The Target column must never show a bare "user:<uuid>" - it should
    resolve to the target's display name (or email, when no display name
    is on file), matching what the actor_label lookup already does.
    """
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]

    resp = admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})
    assert resp.status_code == 200

    events = admin.get("/api/v1/admin/audit-events").json()
    entry = next(e for e in events if e["action"] == "user.portal_admin_granted")
    assert entry["target_type"] == "user"
    assert entry["target_id"] == str(target.id)
    # client_user_a has no display_name in the seed fixture - falls back to email.
    assert entry["target_label"] == target.email
    assert entry["action_label"] == "User Portal Admin Granted"


def test_audit_timeline_target_label_resolves_a_user_target_to_a_name(client_factory, seeded):
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]
    admin.patch(f"/api/v1/admin/users/{target.id}/portal-admin", json={"is_portal_admin": True})

    entries = admin.get("/api/v1/admin/audit-timeline").json()
    entry = next(e for e in entries if e["target_type"] == "user" and e["target_id"] == str(target.id))
    assert entry["target_label"] == target.email


def test_audit_target_label_falls_back_to_a_friendly_type_name_when_unresolvable(client_factory, seeded):
    """
    A target row that no longer exists (or a target_type this endpoint
    doesn't specifically resolve) must still get a readable label - never
    the bare raw "target_type:uuid" string the UI used to show.
    """
    from app.services.audit import record_audit_event

    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    ghost_id = uuid.uuid4()
    record_audit_event(
        db,
        actor_user_id=admin_user.id,
        action="user.portal_admin_revoked",
        correlation_id=str(ghost_id),
        target_type="user",
        target_id=str(ghost_id),
    )

    admin = client_factory("admin")
    events = admin.get("/api/v1/admin/audit-events").json()
    entry = next(e for e in events if e["target_id"] == str(ghost_id))
    assert entry["target_label"] is not None
    assert str(ghost_id) not in entry["target_label"]  # never a bare raw uuid
    assert entry["target_label"].startswith("User (")
