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


def test_preassignment_create_and_approve_lifecycle(client_factory, seeded):
    admin = client_factory("admin")
    client_a = seeded["clients"]["a"]

    created = admin.post(
        "/api/v1/admin/preassignments",
        json={"email": "new.hire@acme.example", "intended_role": "CLIENT_USER", "client_id_hint": str(client_a.id)},
    )
    assert created.status_code == 201
    assert created.json()["status"] == "PENDING"
    preassignment_id = created.json()["id"]

    listed = admin.get("/api/v1/admin/preassignments").json()
    assert any(p["id"] == preassignment_id for p in listed)

    approved = admin.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": STATUS_APPROVED})
    assert approved.status_code == 200
    assert approved.json()["status"] == STATUS_APPROVED

    rejected_invalid = admin.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": "NOT_A_STATUS"})
    assert rejected_invalid.status_code == 400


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
        non_admin.post("/api/v1/admin/announcements", json={"title": "x", "display_area": "News"}).status_code == 403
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
    created = admin.post(
        "/api/v1/admin/preassignments", json={"email": "reject.me@example.com", "intended_role": "DIJI_BP"}
    )
    preassignment_id = created.json()["id"]
    rejected = admin.patch(f"/api/v1/admin/preassignments/{preassignment_id}", json={"status": STATUS_REJECTED})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == STATUS_REJECTED
