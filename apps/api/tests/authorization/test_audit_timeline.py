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
    assert isinstance(response.json()["entries"], list)


def test_scheduled_sync_run_appears_as_a_system_entry(client_factory, seeded):
    _add_scheduled_run(seeded["db"])

    admin = client_factory("admin")
    entries = admin.get("/api/v1/admin/audit-timeline").json()["entries"]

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
    entries = admin.get("/api/v1/admin/audit-timeline").json()["entries"]
    by_correlation = {e["correlation_id"]: e for e in entries}

    success_entry = by_correlation["corr-success"]
    assert success_entry["status"] == "SUCCESS"
    assert success_entry["action_label"] == "BambooHR scheduled synchronization completed"

    failed_entry = by_correlation["corr-failed"]
    assert failed_entry["status"] == "FAILED"
    assert failed_entry["action_label"] == "BambooHR scheduled synchronization failed"
    # v2.30.0: the fixed display-safe summary, not the stored text.
    assert failed_entry["details"]["sanitized_error"] == "Network connection failed during synchronisation"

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

    entries = admin.get("/api/v1/admin/audit-timeline").json()["entries"]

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
    entries = admin.get("/api/v1/admin/audit-timeline").json()["entries"]
    failed_entry = next(e for e in entries if e["status"] == "FAILED")

    # v2.30.0: mapped to the fixed display-safe summary.
    assert failed_entry["details"] == {"sanitized_error": "BambooHR request failed"}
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

    entries = admin.get("/api/v1/admin/audit-timeline").json()["entries"]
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


# ---------------------------------------------------------------------------
# Category classification, pagination, and filters (audit_categories.py +
# the query-param additions to list_audit_timeline).
# ---------------------------------------------------------------------------

from app.models.audit import AuditEvent  # noqa: E402
from app.services.audit_categories import AUDIT_ACTION_CATEGORY  # noqa: E402

from .test_audit_permission_split import _add_audit_event  # noqa: E402
from .test_role_management import _add_user  # noqa: E402


def test_every_known_action_has_a_category_assignment():
    # A regression guard for the classification matrix itself: every action
    # this codebase actually writes must be in the map (deny-by-default only
    # covers a genuinely NEW/unknown action, not one we forgot to classify).
    known_actions = {
        "sync_run.trigger", "derived_access.verify", "derived_access_config.reconcile_all",
        "derived_access.reconciliation_failed", "role.granted", "role.revoked",
        "user.portal_admin_granted", "user.portal_admin_revoked", "user.activate", "user.deactivate",
        "user.owner_protection_enforced", "identity.email_updated", "identity.duplicate_email_detected",
        "user_client_assignment.grant", "user_client_assignment.revoke",
        "manager_employee_assignment.grant", "manager_employee_assignment.revoke",
        "preassignment.create", "preassignment.approved", "preassignment.rejected",
        "preassignment.reopen", "preassignment.convert", "view_as.start", "view_as.end",
        "view_as.expired", "data_explorer.view", "employee.purge", "derived_access.create",
        "derived_access.reactivate", "derived_access.revoke", "derived_access.suppress",
        "derived_access.unsuppress", "derived_access_config.activate", "derived_access_config.pause",
        "derived_access_config.emergency_rollback", "derived_access_config.auto_maintenance_enabled",
        "derived_access_config.auto_maintenance_disabled", "announcement.create",
        "announcement.update", "announcement.delete",
    }
    assert known_actions <= AUDIT_ACTION_CATEGORY.keys()


def test_an_unknown_action_defaults_to_users_access_never_disappears(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    _add_audit_event(db, actor_id=admin_user.id, action="some.brand_new_action_nobody_classified_yet")
    admin = client_factory("admin")

    all_activity = admin.get("/api/v1/admin/audit-timeline").json()
    assert any(e["action"] == "some.brand_new_action_nobody_classified_yet" for e in all_activity["entries"])
    assert all_activity["category_counts"]["users_access"] >= 1

    filtered = admin.get("/api/v1/admin/audit-timeline", params={"category": "users_access"}).json()
    assert any(e["action"] == "some.brand_new_action_nobody_classified_yet" for e in filtered["entries"])


def test_category_filter_and_counts_partition_the_three_categories(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    _add_audit_event(db, actor_id=admin_user.id, action="role.granted")
    _add_audit_event(db, actor_id=admin_user.id, action="announcement.create", target_type="portal_announcement")
    _add_scheduled_run(db)  # sync_operations, synthesized
    admin = client_factory("admin")

    body = admin.get("/api/v1/admin/audit-timeline").json()
    assert body["category_counts"]["users_access"] >= 1
    assert body["category_counts"]["dashboard_content"] >= 1
    assert body["category_counts"]["sync_operations"] >= 1

    users_access = admin.get("/api/v1/admin/audit-timeline", params={"category": "users_access"}).json()
    assert all(e["category"] == "users_access" for e in users_access["entries"])
    assert not any(e["action_label"].startswith("Announcement") for e in users_access["entries"])

    dashboard = admin.get("/api/v1/admin/audit-timeline", params={"category": "dashboard_content"}).json()
    assert all(e["category"] == "dashboard_content" for e in dashboard["entries"])

    # category_counts is stable across which category is currently selected
    assert dashboard["category_counts"] == body["category_counts"]


def test_pagination_returns_exact_total_and_correctly_ordered_pages(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    for i in range(5):
        _add_audit_event(db, actor_id=admin_user.id, action="role.granted", target_id=f"target-{i}")
    admin = client_factory("admin")

    page1 = admin.get("/api/v1/admin/audit-timeline", params={"page": 1, "page_size": 2}).json()
    assert page1["total"] >= 5
    assert len(page1["entries"]) == 2
    assert page1["page"] == 1 and page1["page_size"] == 2

    page2 = admin.get("/api/v1/admin/audit-timeline", params={"page": 2, "page_size": 2}).json()
    assert len(page2["entries"]) == 2
    assert {e["id"] for e in page1["entries"]}.isdisjoint({e["id"] for e in page2["entries"]})
    assert page1["entries"][-1]["timestamp"] >= page2["entries"][0]["timestamp"]


def test_actor_filter_matches_only_that_actor(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    other = _add_user(db, email="other.actor@acme.example")
    _add_audit_event(db, actor_id=admin_user.id, action="role.granted")
    _add_audit_event(db, actor_id=other.id, action="role.granted")
    admin = client_factory("admin")

    body = admin.get("/api/v1/admin/audit-timeline", params={"actor_user_id": str(other.id)}).json()
    assert len(body["entries"]) >= 1
    assert all(e["correlation_id"] == str(other.id) for e in body["entries"])

    _add_scheduled_run(db)
    still_body = admin.get("/api/v1/admin/audit-timeline", params={"actor_user_id": str(other.id)}).json()
    assert not any(e["source"] == "scheduled" for e in still_body["entries"])


def test_action_filter_matches_exact_keys_and_excludes_synthetic_entries(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    _add_audit_event(db, actor_id=admin_user.id, action="role.granted")
    _add_audit_event(db, actor_id=admin_user.id, action="role.revoked")
    _add_audit_event(db, actor_id=admin_user.id, action="announcement.create", target_type="portal_announcement")
    _add_scheduled_run(db)
    admin = client_factory("admin")

    body = admin.get(
        "/api/v1/admin/audit-timeline",
        params={"action": ["role.granted", "role.revoked"]},
    ).json()
    assert {e["action"] for e in body["entries"]} == {"role.granted", "role.revoked"}
    assert not any(e["source"] == "scheduled" for e in body["entries"])


def test_date_range_filter_excludes_events_outside_the_window(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    old_event = AuditEvent(
        actor_user_id=admin_user.id, action="role.granted", correlation_id="old",
        target_type="user", target_id=str(admin_user.id),
        created_at=datetime.now(UTC) - timedelta(days=30),
    )
    db.add(old_event)
    db.commit()
    _add_audit_event(db, actor_id=admin_user.id, action="role.revoked")
    admin = client_factory("admin")

    since = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    body = admin.get("/api/v1/admin/audit-timeline", params={"since": since}).json()
    assert not any(e["id"] == f"audit:{old_event.id}" for e in body["entries"])


def test_search_matches_action_and_actor_but_not_target_text(client_factory, seeded):
    db = seeded["db"]
    admin_user = seeded["users"]["admin"]
    _add_audit_event(db, actor_id=admin_user.id, action="role.granted")
    admin = client_factory("admin")

    by_action = admin.get("/api/v1/admin/audit-timeline", params={"q": "role.granted"}).json()
    assert any(e["action"] == "role.granted" for e in by_action["entries"])

    no_target_match = admin.get(
        "/api/v1/admin/audit-timeline", params={"q": "a target name nobody's action or email contains"}
    ).json()
    assert no_target_match["total"] == 0


def test_operational_only_caller_category_counts_never_include_security_only_categories(client_factory, seeded):
    from app.repositories.rbac import seed_rbac_catalogue

    from .test_audit_permission_split import _grant_ops_manager

    db = seeded["db"]
    seed_rbac_catalogue(db)
    ops_user = _add_user(db, email="ops.counts@dijitalteam.example")
    _grant_ops_manager(db, ops_user)
    seeded["users"]["ops_manager"] = ops_user
    _add_audit_event(db, actor_id=ops_user.id, action="sync_run.trigger", target_type="sync_run")
    _add_audit_event(db, actor_id=ops_user.id, action="announcement.create", target_type="portal_announcement")
    _add_audit_event(db, actor_id=ops_user.id, action="role.granted")

    client = client_factory("ops_manager")
    body = client.get("/api/v1/admin/audit-timeline").json()
    assert body["category_counts"]["dashboard_content"] == 0
    assert body["category_counts"]["users_access"] == 0
    assert body["category_counts"]["sync_operations"] >= 1


def test_timeline_column_sort_by_action_is_deterministic(client_factory, seeded):
    for _ in range(3):
        _add_scheduled_run(seeded["db"])
    admin = client_factory("admin")
    asc = admin.get("/api/v1/admin/audit-timeline?sort=action&dir=asc&page_size=200").json()["entries"]
    desc = admin.get("/api/v1/admin/audit-timeline?sort=action&dir=desc&page_size=200").json()["entries"]
    keys_asc = [(e["action"] or e["action_label"] or "").lower() for e in asc]
    assert keys_asc == sorted(keys_asc)
    keys_desc = [(e["action"] or e["action_label"] or "").lower() for e in desc]
    assert keys_desc == sorted(keys_desc, reverse=True)


def test_timeline_keyset_cursor_pages_forward_without_overlap(client_factory, seeded):
    for _ in range(6):
        _add_scheduled_run(seeded["db"])
    admin = client_factory("admin")
    p1 = admin.get("/api/v1/admin/audit-timeline?page_size=3")
    assert p1.status_code == 200
    cur = p1.headers.get("X-Next-Cursor")
    assert cur, "more than one page of entries -> a next cursor is emitted"
    ids1 = [e["id"] for e in p1.json()["entries"]]

    p2 = admin.get(f"/api/v1/admin/audit-timeline?page_size=3&cursor={cur}")
    assert p2.status_code == 200
    ids2 = [e["id"] for e in p2.json()["entries"]]
    assert set(ids1).isdisjoint(ids2)
    # total + category_counts stay exact regardless of the cursor
    assert p1.json()["total"] == p2.json()["total"]
    assert p1.json()["category_counts"] == p2.json()["category_counts"]


def test_timeline_malformed_cursor_is_400(client_factory):
    r = client_factory("admin").get("/api/v1/admin/audit-timeline?cursor=not-base64!!")
    assert r.status_code == 400
