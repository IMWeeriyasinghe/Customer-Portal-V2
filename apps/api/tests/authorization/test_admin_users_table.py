"""
GET /admin/users - the Phase 4 server-driven table: column sort, the
`role` / `active` / `has_direct_grant` filters, the batched "Access basis"
chips and the `access_basis[]` membership filter (plan 10.1). All additive;
the no-param call is still the historical email-ordered full list
(covered by test_admin_pagination.py).
"""
from datetime import UTC, datetime

from app.models.derived_access import (
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    DerivedAccessGrant,
)
from app.repositories.rbac import grant_permission


def test_sort_by_display_name_desc(client_factory, seeded):
    db = seeded["db"]
    for i, u in enumerate(seeded["users"].values()):
        u.display_name = f"Name {i:02d}"
    db.commit()
    r = client_factory("admin").get("/api/v1/admin/users?sort=display_name&dir=desc")
    assert r.status_code == 200
    names = [u["display_name"] for u in r.json()]
    assert names == sorted(names, reverse=True)


def test_filter_active_false(client_factory, seeded):
    db = seeded["db"]
    seeded["users"]["no_relationship"].is_active = False
    db.commit()
    r = client_factory("admin").get("/api/v1/admin/users?active=false")
    assert r.status_code == 200
    emails = {u["email"] for u in r.json()}
    assert emails == {"orphan@example.com"}


def test_filter_role_portal_administrator_includes_flag_only_admin(client_factory):
    r = client_factory("admin").get("/api/v1/admin/users?role=portal_administrator")
    assert r.status_code == 200
    emails = {u["email"] for u in r.json()}
    # portal_admin holds no user_roles row, only the legacy is_portal_admin flag.
    assert "admin@example.com" in emails
    assert "cu.a@example.com" not in emails


def test_has_direct_grant_filter(client_factory, seeded):
    db = seeded["db"]
    target = seeded["users"]["diji_bp"]
    grant_permission(
        db,
        user_id=target.id,
        permission_key="data_explorer.view",
        granted_by_user_id=seeded["users"]["admin"].id,
        reason="test",
    )
    db.commit()
    r = client_factory("admin").get("/api/v1/admin/users?has_direct_grant=true")
    assert r.status_code == 200
    emails = {u["email"] for u in r.json()}
    assert emails == {"bp@example.com"}


def test_access_basis_chips_present(client_factory):
    rows = {u["email"]: u for u in client_factory("admin").get("/api/v1/admin/users").json()}
    # every active user carries the baseline chip
    assert all("baseline" in u["access_basis"] for u in rows.values())
    # the legacy portal-admin flag surfaces as its own chip
    assert "portal_admin_flag" in rows["admin@example.com"]["access_basis"]
    # a Client-Wide Manager relationship -> client_manager + portal_relationship
    cm = rows["mgr.wide.a@example.com"]["access_basis"]
    assert "client_manager" in cm and "portal_relationship" in cm


def test_access_basis_membership_filter(client_factory, seeded):
    db = seeded["db"]
    bp_user = seeded["users"]["diji_bp"]
    db.add(
        DerivedAccessGrant(
            user_id=bp_user.id,
            entra_object_id=bp_user.entra_object_id,
            kind=KIND_BUSINESS_PARTNER,
            status=GRANT_ACTIVE,
            source="BAMBOOHR_REPORTS_TO",
            source_key=f"bp|{bp_user.id}",
            first_derived_at=datetime.now(UTC),
            last_verified_at=datetime.now(UTC),
        )
    )
    db.commit()
    r = client_factory("admin").get("/api/v1/admin/users?access_basis=derived_bp")
    assert r.status_code == 200
    emails = {u["email"] for u in r.json()}
    assert emails == {"bp@example.com"}

    # OR semantics across multiple tokens
    r2 = client_factory("admin").get(
        "/api/v1/admin/users?access_basis=derived_bp&access_basis=client_manager"
    )
    emails2 = {u["email"] for u in r2.json()}
    assert "bp@example.com" in emails2 and "mgr.wide.a@example.com" in emails2


def test_access_basis_filter_composes_with_pagination_headers(client_factory):
    r = client_factory("admin").get("/api/v1/admin/users?access_basis=baseline&page=1&page_size=5")
    assert r.status_code == 200
    assert r.headers["X-Page"] == "1"
    assert int(r.headers["X-Total-Count"]) >= 1


def test_unknown_access_basis_token_is_ignored(client_factory):
    r = client_factory("admin").get("/api/v1/admin/users?access_basis=not_a_real_token")
    assert r.status_code == 200
    # no predicate contributed -> full list, not an empty one
    assert len(r.json()) >= 8
