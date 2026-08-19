"""
UAT roles/relationships investigation - source tracking. Every portal
relationship table is 100% portal-created today (confirmed by repository
investigation - BambooHR sync never writes to any of them); this asserts
that fact is now an explicit, queryable field on every relationship
endpoint, not merely true "by convention".
"""
from app.models.assignment import CLIENT_USER


def test_grant_relationship_response_includes_source(client_factory, seeded):
    admin = client_factory("admin")
    user = seeded["users"]["diji_bp"]
    client = seeded["clients"]["c"]

    resp = admin.post(
        "/api/v1/admin/user-client-assignments",
        json={"user_id": str(user.id), "client_id": str(client.id), "assignment_type": CLIENT_USER},
    )
    assert resp.status_code == 201
    assert resp.json()["source"] == "PORTAL"


def test_list_relationships_includes_source(client_factory):
    admin = client_factory("admin")
    rows = admin.get("/api/v1/admin/relationships").json()
    assert rows
    assert all(r["source"] == "PORTAL" for r in rows)


def test_user_detail_relationships_and_bp_assignments_include_source(client_factory, seeded):
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]
    detail = admin.get(f"/api/v1/admin/users/{target.id}").json()
    assert all(r["source"] == "PORTAL" for r in detail["relationships"])

    bp_user = seeded["users"]["diji_bp"]
    bp_detail = admin.get(f"/api/v1/admin/users/{bp_user.id}").json()
    assert all(r["source"] == "PORTAL" for r in bp_detail["bp_assignments"])
