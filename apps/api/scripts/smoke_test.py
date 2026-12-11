"""
End-to-end smoke test against a *running* API (dev environment, so the
X-Dev-User-Email bypass is active). Not a pytest suite — this exercises a
real HTTP server and a real (seeded) SQLite database, proving the whole
stack works together, not just individual units.

Usage:
    1. Start the API in another terminal:
       cd apps/api && ENVIRONMENT=dev python -m uvicorn app.main:app --port 8000
    2. Seed if not already done:
       python database/seed/seed_dev.py
    3. Run this script:
       apps/api/.venv/Scripts/python.exe apps/api/scripts/smoke_test.py

Exits non-zero on any failed check.
"""
import sys

import httpx

BASE_URL = "http://127.0.0.1:8000"
FAILURES: list[str] = []


def check(label: str, condition: bool) -> None:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}")
    if not condition:
        FAILURES.append(label)


def dev_headers(email: str) -> dict[str, str]:
    return {"X-Dev-User-Email": email}


def main() -> None:
    client = httpx.Client(base_url=BASE_URL, timeout=10)

    check("GET /health/live -> 200", client.get("/health/live").status_code == 200)
    check("GET /health/ready -> 200", client.get("/health/ready").status_code == 200)

    cfg = client.get("/api/v1/config").json()
    check("GET /api/v1/config reports dev_auth_enabled=true", cfg.get("dev_auth_enabled") is True)

    check("GET /api/v1/me with no auth -> 401", client.get("/api/v1/me").status_code == 401)
    check(
        "GET /api/v1/me with unknown dev email -> 401 (never fabricates a user)",
        client.get("/api/v1/me", headers=dev_headers("nobody@nowhere.example")).status_code == 401,
    )

    # --- Authorization matrix, exercised against a real running server ---
    admin_headers = dev_headers("admin@dijitalteam.example")
    me = client.get("/api/v1/me", headers=admin_headers).json()
    check("Portal Admin /me reports is_portal_admin=true", me.get("is_portal_admin") is True)

    admin_staff = client.get("/api/v1/staff", headers=admin_headers).json()
    check("Portal Admin sees all 5 seeded employees", len(admin_staff) == 5)

    client_user_staff = client.get("/api/v1/staff", headers=dev_headers("client.user.a@acme.example")).json()
    check(
        "Client User (Acme) sees only Acme employees",
        {e["display_name"] for e in client_user_staff} == {"Nadia Silva", "Tharindu Perera"},
    )

    cs_staff = client.get("/api/v1/staff", headers=dev_headers("cs.ab@dijitalteam.example")).json()
    check(
        "Diji CS (Acme & Beta) sees both clients, not Cascade",
        {e["display_name"] for e in cs_staff}
        == {"Nadia Silva", "Tharindu Perera", "Chamari Fernando", "Ruwan Jayasuriya"},
    )

    manager_wide_staff = client.get("/api/v1/staff", headers=dev_headers("manager.wide.a@acme.example")).json()
    check(
        "Client-wide Manager sees current client employees only",
        {e["display_name"] for e in manager_wide_staff} == {"Nadia Silva", "Tharindu Perera"},
    )

    team_staff = client.get("/api/v1/staff", headers=dev_headers("manager.team.b@beta.example")).json()
    check(
        "Team-scoped Manager sees only explicit team members",
        {e["display_name"] for e in team_staff} == {"Chamari Fernando"},
    )

    empty_team_staff = client.get("/api/v1/staff", headers=dev_headers("manager.empty.b@beta.example")).json()
    check("Team-scoped Manager with empty team sees zero employees", empty_team_staff == [])

    bp_staff = client.get("/api/v1/staff", headers=dev_headers("bp@dijitalteam.example")).json()
    check("Diji BP sees only the assigned employee", {e["display_name"] for e in bp_staff} == {"Nadia Silva"})

    revoked_staff = client.get("/api/v1/staff", headers=dev_headers("revoked@example.com")).json()
    check("Revoked relationship grants no access", revoked_staff == [])

    orphan_staff = client.get("/api/v1/staff", headers=dev_headers("orphan@example.com")).json()
    check("Authenticated user with no relationship sees nothing", orphan_staff == [])

    check(
        "Non-admin -> 403 on admin API",
        client.get("/api/v1/admin/users", headers=dev_headers("client.user.a@acme.example")).status_code == 403,
    )
    check(
        "Admin -> 200 on admin API",
        client.get("/api/v1/admin/users", headers=admin_headers).status_code == 200,
    )

    # --- Cross-employee isolation on detail/leave endpoints ---
    beta_employee_id = next(e["employee_id"] for e in admin_staff if e["display_name"] == "Chamari Fernando")
    client_user_headers = dev_headers("client.user.a@acme.example")
    check(
        "Out-of-scope employee detail -> 404 (not 403 - existence never revealed)",
        client.get(f"/api/v1/staff/{beta_employee_id}", headers=client_user_headers).status_code == 404,
    )
    check(
        "Out-of-scope employee leave-balances -> 404, identical scope to detail",
        client.get(f"/api/v1/staff/{beta_employee_id}/leave-balances", headers=client_user_headers).status_code
        == 404,
    )

    # --- Dashboard ---
    dashboard = client.get("/api/v1/dashboard", headers=client_user_headers).json()
    check("Dashboard returns at least one hero item", len(dashboard.get("hero", [])) >= 1)

    # --- Leave data for an in-scope employee ---
    nadia_id = next(e["employee_id"] for e in admin_staff if e["display_name"] == "Nadia Silva")
    balances = client.get(f"/api/v1/staff/{nadia_id}/leave-balances", headers=admin_headers).json()
    check("Nadia has leave balance rows", len(balances) >= 1)
    requests_ = client.get(f"/api/v1/staff/{nadia_id}/leave-requests", headers=admin_headers).json()
    check("Nadia has leave request rows", len(requests_) >= 1)

    # --- v2.25.0 Merchandise catalogue (all users see it) ---
    catalogue = client.get("/api/v1/merchandise/catalogue", headers=client_user_headers).json()
    check("Merchandise catalogue visible to client user (200)", "items" in catalogue)
    check("Merchandise catalogue read_only=False for eligible client user", catalogue.get("read_only") is False)
    bp_catalogue = client.get(
        "/api/v1/merchandise/catalogue", headers=dev_headers("bp@dijitalteam.example")
    ).json()
    check("Merchandise catalogue visible to DIJI_CS in read-only mode", bp_catalogue.get("read_only") is True)
    my_requests = client.get("/api/v1/merchandise/my-requests", headers=client_user_headers)
    check("My Requests endpoint returns 200", my_requests.status_code == 200)

    client.close()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED:")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("All smoke checks passed.")


if __name__ == "__main__":
    main()
