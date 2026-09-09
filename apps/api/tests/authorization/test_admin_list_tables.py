"""
Phase 4 server-driven table params for the remaining Management lists:
GET /admin/relationships, /admin/preassignments, /admin/announcements.
All additive - the no-param call keeps its historical behaviour.
"""
from datetime import UTC, date, datetime, timedelta

from app.models.announcement import PortalAnnouncement
from app.models.preassignment import PortalPreassignment


def test_relationships_sort_and_status_filter(client_factory, seeded):
    c = client_factory("admin")
    r = c.get("/api/v1/admin/relationships?sort=client_name&dir=asc&status=ACTIVE")
    assert r.status_code == 200
    rows = r.json()
    assert rows and all(row["status"] == "ACTIVE" for row in rows)
    names = [row["client_name"] for row in rows]
    assert names == sorted(names)


def test_relationships_assignment_type_filter(client_factory):
    r = client_factory("admin").get(
        "/api/v1/admin/relationships?assignment_type=CLIENT_MANAGER"
    )
    assert r.status_code == 200
    assert all(row["assignment_type"] == "CLIENT_MANAGER" for row in r.json())


def test_preassignments_sort_by_email(client_factory, seeded):
    db = seeded["db"]
    for e in ("zeta@example.com", "alpha@example.com", "mike@example.com"):
        db.add(PortalPreassignment(email=e, email_normalized=e, intended_role="CLIENT_USER", status="PENDING"))
    db.commit()
    r = client_factory("admin").get("/api/v1/admin/preassignments?sort=email&dir=asc&page=1&page_size=50")
    assert r.status_code == 200
    emails = [row["email"] for row in r.json()]
    assert emails == sorted(emails)


def test_announcements_status_and_area_filter(client_factory, seeded):
    db = seeded["db"]
    today = datetime.now(UTC).date()
    db.add(PortalAnnouncement(title="Future hero", subtitle="s", display_area="Hero",
                              is_active=True, sort_order=5, start_date=today + timedelta(days=10)))
    db.add(PortalAnnouncement(title="Old news", subtitle="s", display_area="News",
                              is_active=True, sort_order=6, end_date=today - timedelta(days=3)))
    db.commit()

    scheduled = client_factory("admin").get("/api/v1/admin/announcements?status=scheduled")
    assert scheduled.status_code == 200
    assert {a["title"] for a in scheduled.json()} == {"Future hero"}

    expired = client_factory("admin").get("/api/v1/admin/announcements?status=expired")
    assert {a["title"] for a in expired.json()} == {"Old news"}

    hero = client_factory("admin").get("/api/v1/admin/announcements?display_area=Hero&sort=title&dir=asc")
    assert all(a["display_area"] == "Hero" for a in hero.json())
    titles = [a["title"] for a in hero.json()]
    assert titles == sorted(titles)


def test_announcements_out_carries_updated_at(client_factory):
    rows = client_factory("admin").get("/api/v1/admin/announcements?page=1&page_size=10").json()
    assert rows
    assert "updated_at" in rows[0]


def test_announcements_no_param_call_unchanged(client_factory):
    r = client_factory("admin").get("/api/v1/admin/announcements")
    assert r.status_code == 200
    assert "X-Page" not in r.headers


def test_manager_employee_assignments_list_has_joined_labels(client_factory):
    r = client_factory("admin").get("/api/v1/admin/manager-employee-assignments")
    assert r.status_code == 200
    rows = r.json()
    assert rows, "conftest seeds one team member (emp_b1 under manager_team_b)"
    row = rows[0]
    assert row["manager_email"] == "mgr.team.b@example.com"
    assert row["client_name"] == "Beta Logistics"
    assert row["employee_display_name"]
    assert row["status"] == "ACTIVE"


def test_manager_employee_assignments_filter_by_relationship(client_factory):
    all_rows = client_factory("admin").get("/api/v1/admin/manager-employee-assignments").json()
    rel_id = all_rows[0]["user_client_assignment_id"]
    scoped = client_factory("admin").get(
        f"/api/v1/admin/manager-employee-assignments?user_client_assignment_id={rel_id}"
    )
    assert scoped.status_code == 200
    assert all(row["user_client_assignment_id"] == rel_id for row in scoped.json())


def test_manager_employee_assignments_requires_team_or_access_permission(client_factory):
    # a Client User has neither team_assignments.manage nor access.manage
    r = client_factory("client_user_a").get("/api/v1/admin/manager-employee-assignments")
    assert r.status_code == 403


_ = date
