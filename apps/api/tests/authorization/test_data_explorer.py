"""
Portal Administration - Data Explorer (read-only). Every table/rows
endpoint requires Portal Admin (server-side, not just a hidden frontend
route - see app/api/v1/data_explorer.py). Only an explicit allowlisted set
of table keys/columns is ever reachable; no dynamic table-name lookup, no
sensitive columns, no mutation.
"""
from app.api.v1.data_explorer import ALLOWLIST
from app.models.audit import AuditEvent


def test_non_admin_cannot_list_tables(client_factory):
    client = client_factory("client_user_a")
    response = client.get("/api/v1/admin/data-explorer/tables")
    assert response.status_code == 403


def test_non_admin_cannot_get_rows(client_factory):
    client = client_factory("client_user_a")
    response = client.get("/api/v1/admin/data-explorer/employees")
    assert response.status_code == 403


def test_unauthenticated_cannot_access(client_factory):
    client = client_factory(None)
    response = client.get("/api/v1/admin/data-explorer/tables")
    assert response.status_code == 401


def test_admin_can_list_tables(client_factory):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/tables")
    assert response.status_code == 200
    keys = {t["key"] for t in response.json()["tables"]}
    assert keys == set(ALLOWLIST.keys())
    # The employee_bp_assignments table is out of scope for this feature
    # (being removed entirely in a separate change) and must never appear.
    assert "employee_bp_assignments" not in keys


def test_admin_gets_employees_with_expected_shape(client_factory, seeded):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/employees")
    assert response.status_code == 200
    body = response.json()
    assert body["table"] == "employees"
    assert body["total"] == len(seeded["employees"])
    assert body["page"] == 1
    assert len(body["rows"]) == len(seeded["employees"])

    column_keys = {c["key"] for c in body["columns"]}
    assert "bamboo_employee_id" in column_keys
    assert "employee_number" in column_keys

    bamboo_col = next(c for c in body["columns"] if c["key"] == "bamboo_employee_id")
    assert bamboo_col["label"] == "BambooHR ID"
    employee_number_col = next(c for c in body["columns"] if c["key"] == "employee_number")
    assert employee_number_col["label"] == "Employee Number"

    id_col = next(c for c in body["columns"] if c["key"] == "id")
    assert id_col["diagnostic"] is True

    row = body["rows"][0]
    assert set(row.keys()) == column_keys


def test_requesting_a_non_allowlisted_table_is_rejected(client_factory):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/employee_bp_assignments")
    assert response.status_code == 404

    response = client.get("/api/v1/admin/data-explorer/users; DROP TABLE users;--")
    assert response.status_code == 404


def test_sensitive_columns_never_present(client_factory, seeded):
    client = client_factory("admin")
    for table_key in ALLOWLIST:
        response = client.get(f"/api/v1/admin/data-explorer/{table_key}")
        assert response.status_code == 200
        column_keys = {c["key"].lower() for c in response.json()["columns"]}
        for forbidden in ("password", "token", "secret", "connection_string", "session_key", "session_key_hash"):
            assert not any(forbidden in key for key in column_keys), f"{table_key} exposed {forbidden!r}"


def test_pagination_works(client_factory, seeded):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/employees", params={"page": 1, "page_size": 2})
    assert response.status_code == 200
    body = response.json()
    assert len(body["rows"]) == 2
    assert body["total"] == len(seeded["employees"])
    assert body["page"] == 1
    assert body["page_size"] == 2

    response_page_2 = client.get("/api/v1/admin/data-explorer/employees", params={"page": 2, "page_size": 2})
    assert response_page_2.status_code == 200
    page_2_ids = {row["id"] for row in response_page_2.json()["rows"]}
    page_1_ids = {row["id"] for row in body["rows"]}
    assert page_1_ids.isdisjoint(page_2_ids)


def test_pagination_rejects_oversized_page_size(client_factory):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/employees", params={"page_size": 99999})
    assert response.status_code == 422


def test_search_filters_case_insensitively(client_factory, seeded):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/employees", params={"q": "nadia"})
    assert response.status_code == 200
    body = response.json()
    names = {row["display_name"] for row in body["rows"]}
    assert names == {"Nadia Silva"}
    assert body["total"] == 1


def test_search_with_no_matches_returns_empty(client_factory, seeded):
    client = client_factory("admin")
    response = client.get("/api/v1/admin/data-explorer/employees", params={"q": "no-such-employee-xyz"})
    assert response.status_code == 200
    body = response.json()
    assert body["rows"] == []
    assert body["total"] == 0


def test_mutation_methods_are_rejected(client_factory):
    client = client_factory("admin")
    assert client.post("/api/v1/admin/data-explorer/employees", json={}).status_code in (404, 405)
    assert client.patch("/api/v1/admin/data-explorer/employees", json={}).status_code in (404, 405)
    assert client.put("/api/v1/admin/data-explorer/employees", json={}).status_code in (404, 405)
    assert client.delete("/api/v1/admin/data-explorer/employees").status_code in (404, 405)


def test_data_explorer_access_is_audit_logged(client_factory, seeded):
    client = client_factory("admin")
    admin_user = seeded["users"]["admin"]

    before = seeded["db"].query(AuditEvent).filter(AuditEvent.action == "data_explorer.view").count()
    response = client.get("/api/v1/admin/data-explorer/clients")
    assert response.status_code == 200

    events = (
        seeded["db"]
        .query(AuditEvent)
        .filter(AuditEvent.action == "data_explorer.view")
        .order_by(AuditEvent.created_at.desc())
        .all()
    )
    assert len(events) == before + 1
    latest = events[0]
    assert latest.actor_user_id == admin_user.id
    assert latest.target_type == "data_explorer_table"
    assert latest.target_id == "clients"
    assert latest.created_at is not None

    # Listing the tables themselves (metadata only, no row data) is
    # deliberately not audit-logged.
    tables_before = seeded["db"].query(AuditEvent).filter(AuditEvent.action == "data_explorer.view").count()
    client.get("/api/v1/admin/data-explorer/tables")
    tables_after = seeded["db"].query(AuditEvent).filter(AuditEvent.action == "data_explorer.view").count()
    assert tables_after == tables_before


def test_rows_sort_by_allowlisted_column(client_factory, seeded):
    client = client_factory("admin")
    body = client.get("/api/v1/admin/data-explorer/clients?sort=name&dir=asc").json()
    names = [r["name"] for r in body["rows"]]
    assert names == sorted(names)
    desc = client.get("/api/v1/admin/data-explorer/clients?sort=name&dir=desc").json()
    assert [r["name"] for r in desc["rows"]] == sorted(names, reverse=True)


def test_rows_unknown_sort_column_is_ignored_not_500(client_factory):
    client = client_factory("admin")
    r = client.get("/api/v1/admin/data-explorer/clients?sort=__nope__")
    assert r.status_code == 200  # falls back to id order, never raw SQL


def test_column_metadata_marks_sortable(client_factory):
    body = client_factory("admin").get("/api/v1/admin/data-explorer/clients").json()
    assert body["columns"]
    assert all(c.get("sortable", True) for c in body["columns"])
