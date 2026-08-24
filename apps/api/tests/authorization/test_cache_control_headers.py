"""
Cache-Control header policy: only GET /api/v1/calendar/holidays is safe
to cache (identical for every caller, non-personalized). Every other
JSON endpoint - personalized/scoped data (/me, /dashboard, /staff,
/leave/*) and every /admin/* route - must default to
`private, no-store` (app/main.py's default_no_store_cache_control
middleware) so a browser or intermediary never caches one user's data
and serves it to another.
"""


def test_me_endpoint_is_never_cacheable(client_factory):
    response = client_factory("client_user_a").get("/api/v1/me")
    assert response.headers["cache-control"] == "private, no-store"


def test_staff_endpoint_is_never_cacheable(client_factory):
    response = client_factory("client_user_a").get("/api/v1/staff")
    assert response.headers["cache-control"] == "private, no-store"


def test_dashboard_endpoint_is_never_cacheable(client_factory):
    response = client_factory("client_user_a").get("/api/v1/dashboard")
    assert response.headers["cache-control"] == "private, no-store"


def test_leave_endpoints_are_never_cacheable(client_factory):
    client = client_factory("client_user_a")
    for path in ("/api/v1/leave/team-balances", "/api/v1/leave/recent-requests"):
        response = client.get(path)
        assert response.headers["cache-control"] == "private, no-store", path


def test_admin_endpoints_are_never_cacheable(client_factory):
    admin = client_factory("admin")
    paths = (
        "/api/v1/admin/users",
        "/api/v1/admin/clients",
        "/api/v1/admin/sync-runs",
        "/api/v1/admin/audit-events",
    )
    for path in paths:
        response = admin.get(path)
        assert response.headers["cache-control"] == "private, no-store", path
        assert "public" not in response.headers["cache-control"]
        assert "max-age" not in response.headers["cache-control"]


def test_calendar_holidays_is_the_only_publicly_cacheable_endpoint(client_factory):
    response = client_factory("client_user_a").get("/api/v1/calendar/holidays?year=2026")
    assert response.headers["cache-control"] == "public, max-age=3600"
