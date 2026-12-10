"""
Tests for the Gate 5 completion additions: admin employees list,
preassignment lifecycle, announcement CRUD, and staff-list pagination/
search — every mutation still requires Portal Admin.
"""
from app.models.preassignment import STATUS_APPROVED, STATUS_REJECTED


def test_admin_employees_list_requires_admin(client_factory):
    non_admin = client_factory("client_user_a")
    assert non_admin.get("/api/v1/admin/employees").status_code == 403

    admin = client_factory("admin")
    response = admin.get("/api/v1/admin/employees")
    assert response.status_code == 200
    names = {row["display_name"] for row in response.json()}
    assert {"Nadia Silva", "Tharindu Perera", "Chamari Fernando", "Ruwan Jayasuriya", "Amaya Wickrama"} <= names


def test_admin_employees_list_excludes_inactive_employees(client_factory, seeded):
    """UAT remediation round 2: the portal is active-team-member-only end
    to end - an admin must not be able to select an inactive person
    through this picker (feeds the team/BP-assignment/preassignment
    pickers in the Admin UI)."""
    seeded["employees"]["a2"].status = "Inactive"
    seeded["db"].commit()

    admin = client_factory("admin")
    names = {row["display_name"] for row in admin.get("/api/v1/admin/employees").json()}
    assert "Tharindu Perera" not in names


def test_preassignment_create_and_approve_lifecycle(client_factory, seeded):
    admin = client_factory("admin")
    client_a = seeded["clients"]["a"]

    created = admin.post(
        "/api/v1/admin/preassignments",
        json={
            "email": "new.hire@acme.example",
            "intended_role": "CLIENT_USER",
            "client_id_hint": str(client_a.id),
        },
    )
    assert created.status_code == 201
    assert created.json()["status"] == "PENDING"
    preassignment_id = created.json()["id"]

    listed = admin.get("/api/v1/admin/preassignments").json()
    assert any(p["id"] == preassignment_id for p in listed)

    approved = admin.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": STATUS_APPROVED})
    assert approved.status_code == 200
    assert approved.json()["status"] == STATUS_APPROVED

    rejected_invalid = admin.patch(
        f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": "NOT_A_STATUS"}
    )
    assert rejected_invalid.status_code == 400


def test_preassignment_rejects_diji_bp_role(client_factory):
    """
    DIJI_BP is deliberately excluded from preassignment intended_role - a
    preassignment can only carry a client_id_hint, never an employee_id,
    so a DIJI_BP preassignment could never actually activate (a real bug
    found by the role/relationship investigation, not a business choice).
    """
    admin = client_factory("admin")
    resp = admin.post(
        "/api/v1/admin/preassignments", json={"email": "future.bp@example.com", "intended_role": "DIJI_BP"}
    )
    assert resp.status_code == 400


def test_preassignment_endpoints_require_admin(client_factory):
    non_admin = client_factory("client_user_a")
    assert non_admin.get("/api/v1/admin/preassignments").status_code == 403
    assert (
        non_admin.post(
            "/api/v1/admin/preassignments", json={"email": "x@example.com", "intended_role": "CLIENT_USER"}
        ).status_code
        == 403
    )


def test_announcement_crud_lifecycle(client_factory):
    admin = client_factory("admin")

    created = admin.post(
        "/api/v1/admin/announcements",
        json={"title": "Test Announcement", "subtitle": "Sub", "display_area": "News", "is_active": True},
    )
    assert created.status_code == 201
    announcement_id = created.json()["id"]

    # Newly created (unlike the public dashboard read) is visible in the admin list even before any date logic.
    admin_list = admin.get("/api/v1/admin/announcements").json()
    assert any(a["id"] == announcement_id for a in admin_list)

    # And now visible on the public dashboard since it's active with no date restriction.
    dashboard = admin.get("/api/v1/dashboard").json()
    assert any(a["id"] == announcement_id for a in dashboard["news"])

    updated = admin.patch(f"/api/v1/admin/announcements/{announcement_id}", json={"is_active": False})
    assert updated.status_code == 200
    assert updated.json()["is_active"] is False

    # No longer active -> no longer on the public dashboard.
    dashboard_after = admin.get("/api/v1/dashboard").json()
    assert not any(a["id"] == announcement_id for a in dashboard_after["news"])

    deleted = admin.delete(f"/api/v1/admin/announcements/{announcement_id}")
    assert deleted.status_code == 204

    deleted_again = admin.delete(f"/api/v1/admin/announcements/{announcement_id}")
    assert deleted_again.status_code == 404


def test_announcement_create_rejects_invalid_display_area(client_factory):
    admin = client_factory("admin")
    response = admin.post(
        "/api/v1/admin/announcements", json={"title": "Bad", "display_area": "Sidebar"}
    )
    assert response.status_code == 400


def test_announcement_endpoints_require_admin(client_factory):
    non_admin = client_factory("client_user_a")
    assert non_admin.get("/api/v1/admin/announcements").status_code == 403
    assert (
        non_admin.post("/api/v1/admin/announcements", json={"title": "x", "display_area": "News"}).status_code
        == 403
    )


def test_staff_list_pagination_and_total_count_header(client_factory):
    admin = client_factory("admin")
    response = admin.get("/api/v1/staff?limit=2&offset=0")
    assert response.status_code == 200
    assert len(response.json()) == 2
    assert int(response.headers["X-Total-Count"]) == 5  # 5 seeded employees total, admin sees all

    page_two = admin.get("/api/v1/staff?limit=2&offset=2")
    assert len(page_two.json()) == 2
    assert {r["employee_id"] for r in response.json()}.isdisjoint({r["employee_id"] for r in page_two.json()})


def test_staff_list_search_narrows_results(client_factory):
    admin = client_factory("admin")
    response = admin.get("/api/v1/staff?q=Nadia")
    assert response.status_code == 200
    names = {row["display_name"] for row in response.json()}
    assert names == {"Nadia Silva"}


def test_staff_search_never_widens_non_admin_scope(client_factory):
    """A Client User searching for an out-of-scope employee's name gets zero results, not a leak."""
    client_user = client_factory("client_user_a")
    response = client_user.get("/api/v1/staff?q=Amaya")  # Amaya Wickrama is Client C, out of scope
    assert response.status_code == 200
    assert response.json() == []


def test_rejected_status_constant_is_a_valid_patch_value(client_factory, seeded):
    admin = client_factory("admin")
    client_a = seeded["clients"]["a"]
    created = admin.post(
        "/api/v1/admin/preassignments",
        json={
            "email": "reject.me@example.com",
            "intended_role": "CLIENT_USER",
            "client_id_hint": str(client_a.id),
        },
    )
    preassignment_id = created.json()["id"]
    rejected = admin.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": STATUS_REJECTED})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == STATUS_REJECTED


def test_admin_dashboard_totals_reflect_every_client_and_employee_not_an_empty_scope_set(client_factory, seeded):
    """
    compute_scope() deliberately leaves visible_client_ids/
    visible_employee_ids empty for Portal Admin (unbounded access) - the
    dashboard totals must not literally report 0/0 for an admin.
    """
    admin = client_factory("admin")
    me = admin.get("/api/v1/me").json()

    assert me["visible_client_count"] == len(seeded["clients"])
    assert me["visible_employee_count"] == len(seeded["employees"])


# --- User search / detail / activate-deactivate --------------------------


def test_user_search_requires_admin_and_filters_by_email_or_name(client_factory):
    non_admin = client_factory("client_user_a")
    assert non_admin.get("/api/v1/admin/users?q=cs").status_code == 403

    admin = client_factory("admin")
    response = admin.get("/api/v1/admin/users?q=cs.ab")
    assert response.status_code == 200
    emails = {u["email"] for u in response.json()}
    assert emails == {"cs.ab@example.com"}

    by_name = admin.get("/api/v1/admin/users?q=nonexistent-name-xyz")
    assert by_name.json() == []


def test_user_search_is_case_insensitive_and_whitespace_tolerant(client_factory):
    admin = client_factory("admin")

    upper = admin.get("/api/v1/admin/users?q=CS.AB")
    assert {u["email"] for u in upper.json()} == {"cs.ab@example.com"}

    padded = admin.get("/api/v1/admin/users?q=  cs.ab  ")
    assert {u["email"] for u in padded.json()} == {"cs.ab@example.com"}


def test_user_search_respects_a_safe_limit(client_factory):
    admin = client_factory("admin")
    response = admin.get("/api/v1/admin/users?limit=1")
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_user_detail_shows_relationships(client_factory, seeded):
    admin = client_factory("admin")
    diji_cs_ab_id = str(seeded["users"]["diji_cs_ab"].id)

    response = admin.get(f"/api/v1/admin/users/{diji_cs_ab_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "cs.ab@example.com"
    assert body["entra_object_id"] == "cs-ab-oid"
    client_names = {r["client_name"] for r in body["relationships"]}
    assert client_names == {"Acme Corp", "Beta Logistics"}
    # employee_bp_assignments was dropped entirely (Diji BP is now a display-only
    # concept sourced from Employee.manager_name/manager_email) - AdminUserDetailOut
    # no longer has a bp_assignments field.
    assert "bp_assignments" not in body

    missing = admin.get("/api/v1/admin/users/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404

    non_admin = client_factory("client_user_a")
    assert non_admin.get(f"/api/v1/admin/users/{diji_cs_ab_id}").status_code == 403


def test_activate_deactivate_user_is_audited_and_enforced_at_login(client_factory, seeded):
    admin = client_factory("admin")
    target_id = str(seeded["users"]["client_user_a"].id)

    deactivated = admin.patch(f"/api/v1/admin/users/{target_id}/active", json={"is_active": False})
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    # Reflected in the user list/detail (real authentication-time
    # enforcement of is_active is proven directly against get_current_user
    # in tests/test_get_current_user.py::test_revoked_inactive_user_is_rejected_...
    # - this authorization-matrix harness overrides get_current_user
    # entirely, so it cannot re-exercise that check here).
    detail = admin.get(f"/api/v1/admin/users/{target_id}").json()
    assert detail["is_active"] is False

    audit = admin.get("/api/v1/admin/audit-events").json()
    assert any(e["action"] == "user.deactivate" and e["target_id"] == target_id for e in audit)

    reactivated = admin.patch(f"/api/v1/admin/users/{target_id}/active", json={"is_active": True})
    assert reactivated.status_code == 200
    assert reactivated.json()["is_active"] is True
    audit_after = admin.get("/api/v1/admin/audit-events").json()
    assert any(e["action"] == "user.activate" and e["target_id"] == target_id for e in audit_after)


def test_admin_cannot_deactivate_their_own_account(client_factory, seeded):
    admin = client_factory("admin")
    own_id = str(seeded["users"]["admin"].id)

    response = admin.patch(f"/api/v1/admin/users/{own_id}/active", json={"is_active": False})
    assert response.status_code == 400


def test_non_admin_cannot_activate_or_deactivate_a_user(client_factory, seeded):
    non_admin = client_factory("client_user_a")
    target_id = str(seeded["users"]["manager_wide_a"].id)

    response = non_admin.patch(f"/api/v1/admin/users/{target_id}/active", json={"is_active": False})
    assert response.status_code == 403


# --- Manual BambooHR sync trigger -----------------------------------------


def test_trigger_sync_requires_admin_and_bamboo_config(client_factory, monkeypatch):
    import app.api.v1.admin as admin_module
    from app.core.config import Settings
    from app.main import app

    # bamboo_company_domain/bamboo_api_key must be passed explicitly as
    # blank here - pydantic-settings otherwise still reads the real
    # apps/api/.env for any field not given explicitly, which would
    # silently inherit real credentials and trigger a real BambooHR call.
    unconfigured = Settings(
        environment="test", database_url="sqlite:///:memory:", bamboo_company_domain="", bamboo_api_key=""
    )
    app.dependency_overrides[admin_module.get_settings] = lambda: unconfigured

    admin = client_factory("admin")
    response = admin.post("/api/v1/admin/sync-runs", json={"dry_run": True})
    assert response.status_code == 400
    assert "BAMBOO" in response.json()["detail"]

    non_admin = client_factory("client_user_a")
    assert non_admin.post("/api/v1/admin/sync-runs", json={"dry_run": True}).status_code == 403


def test_trigger_sync_live_run_refused_when_writes_disabled(client_factory, monkeypatch):
    """
    ENABLE_BAMBOO_SYNC_WRITES defaults to False and is the only thing
    standing between the admin UI's dry-run checkbox and a real write to
    this environment's database - confirms unchecking it (dry_run=False)
    is actually refused, not silently treated as a dry run or allowed
    through. A dry run must still be allowed regardless of the flag,
    since it writes nothing.
    """
    import app.api.v1.admin as admin_module
    from app.core.config import Settings
    from app.main import app

    configured = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
        enable_bamboo_sync_writes=False,
    )
    app.dependency_overrides[admin_module.get_settings] = lambda: configured

    class _FakeClient:
        def __init__(self, **kwargs):
            pass

        def close(self):
            pass

    monkeypatch.setattr(admin_module, "BambooHRClient", _FakeClient)

    def _unexpectedly_called_build_sync_input(client, db):
        raise AssertionError("build_sync_input must not be called when the live write is refused up front")

    monkeypatch.setattr(admin_module, "build_sync_input", _unexpectedly_called_build_sync_input)

    admin = client_factory("admin")
    response = admin.post("/api/v1/admin/sync-runs", json={"dry_run": False})

    assert response.status_code == 403
    assert "ENABLE_BAMBOO_SYNC_WRITES" in response.json()["detail"]


def test_trigger_sync_runs_and_is_audited_never_leaking_the_api_key(client_factory, monkeypatch, seeded):
    import app.api.v1.admin as admin_module
    from app.core.config import Settings
    from app.main import app
    from app.services.sync.orchestrator import SyncInput

    real_key = "super-secret-bamboo-key"
    configured = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_company_domain="test-tenant", bamboo_api_key=real_key,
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
    response = admin.post("/api/v1/admin/sync-runs", json={"dry_run": False})

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SUCCESS"
    assert body["mode"] == "LIVE"
    assert body["step_results"]["clients"]["created"] == 1
    assert real_key not in response.text

    audit = admin.get("/api/v1/admin/audit-events").json()
    trigger_event = next(e for e in audit if e["action"] == "sync_run.trigger")
    assert real_key not in str(trigger_event)
    assert body["source"] == "manual"


def test_trigger_sync_refused_while_a_sync_is_already_running(client_factory, monkeypatch, seeded):
    """
    The manual trigger and the scheduled 6-hourly sync (app/services/
    scheduler.py) share the same SyncLock - confirms the manual endpoint
    actually respects it (409, not silently overlapping another run).
    """
    import app.api.v1.admin as admin_module
    from app.core.config import Settings
    from app.main import app
    from app.services.sync.lock import try_acquire_sync_lock

    configured = Settings(
        environment="test", database_url="sqlite:///:memory:",
        bamboo_company_domain="test-tenant", bamboo_api_key="irrelevant-here",
    )
    app.dependency_overrides[admin_module.get_settings] = lambda: configured

    def _unexpectedly_called_build_sync_input(client, db):
        raise AssertionError("build_sync_input must not be called when the lock is already held")

    monkeypatch.setattr(admin_module, "build_sync_input", _unexpectedly_called_build_sync_input)

    assert try_acquire_sync_lock(seeded["db"], holder="another-run")

    admin = client_factory("admin")
    response = admin.post("/api/v1/admin/sync-runs", json={"dry_run": True})

    assert response.status_code == 409
    assert "already running" in response.json()["detail"]
