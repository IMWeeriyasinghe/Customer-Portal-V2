"""
Client Services - Brochures & Documents (v2.16.0).

Proves: relationship-based eligibility (Client User / Client Manager / Diji CS
only, active relationships only, never role breadth alone), cross-client
isolation on list and content (404, indistinguishable from missing), Management
CRUD gated on client_documents.manage, View-As read-through + write refusal,
PDF validation and size limit, the safe replace/delete lifecycle, audit rows,
and that the any-authenticated-user dashboard media proxy can never reach a
client document.
"""
import io
from pathlib import Path

import pytest

from app.core.config import Settings, get_settings
from app.main import app
from app.models.audit import AuditEvent
from app.models.client_document import ClientDocument
from app.models.rbac import UserPermissionGrant

_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
_PDF_V2 = b"%PDF-1.7\n% replacement\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
_NOT_PDF = b"MZ\x90\x00 this is an executable renamed to .pdf"
_TRUNCATED_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"  # header but no %%EOF trailer


@pytest.fixture()
def docs_settings(tmp_path):
    settings = Settings(
        announcement_media_dir=str(tmp_path / "media"),
        client_documents_dir=str(tmp_path / "client-documents"),
        client_document_max_bytes=1024,
        content_storage_backend="local",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(get_settings, None)


def _upload(
    c, client_id, *, title="Product brochure", description="2027 range", body=_PDF, filename="brochure.pdf"
):
    return c.post(
        "/api/v1/admin/client-documents",
        data={"client_id": str(client_id), "title": title, "description": description},
        files={"file": (filename, io.BytesIO(body), "application/pdf")},
    )


@pytest.fixture()
def docs(seeded, client_factory, docs_settings):
    """One document for client A and one for client B, uploaded by the admin."""
    admin = client_factory("admin")
    a = _upload(admin, seeded["clients"]["a"].id, title="Acme brochure")
    b = _upload(admin, seeded["clients"]["b"].id, title="Beta brochure")
    assert a.status_code == 201, a.text
    assert b.status_code == 201, b.text
    return {"a": a.json(), "b": b.json()}


def _titles(resp) -> set[str]:
    return {d["title"] for group in resp.json() for d in group["documents"]}


# --------------------------------------------------------------------------- #
# Eligibility + isolation                                                     #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("user_key", "expected"),
    [
        ("client_user_a", {"Acme brochure"}),                   # Client User on A
        ("manager_wide_a", {"Acme brochure"}),                  # client-wide Client Manager on A
        ("manager_team_b", {"Beta brochure"}),                  # team-scoped Client Manager on B
        ("manager_team_empty_b", {"Beta brochure"}),            # team-scoped, zero team members
        ("diji_cs_ab", {"Acme brochure", "Beta brochure"}),     # Diji CS on A and B
        ("diji_bp", set()),                                     # no client relationship
        ("no_relationship", set()),
        ("revoked_client_user_a", set()),                       # REVOKED relationship
        ("admin", set()),                                       # breadth alone is not eligibility
    ],
)
def test_list_is_limited_to_the_users_own_related_clients(client_factory, docs, user_key, expected):
    resp = client_factory(user_key).get("/api/v1/client-documents")
    assert resp.status_code == 200
    assert _titles(resp) == expected


def test_me_client_services_matches_endpoint_eligibility(client_factory, seeded, docs):
    a, b = str(seeded["clients"]["a"].id), str(seeded["clients"]["b"].id)
    expectations = {
        "client_user_a": [a],
        "diji_cs_ab": sorted([a, b]),
        "manager_team_b": [b],
        "no_relationship": None,
        "admin": None,
        "revoked_client_user_a": None,
    }
    for user_key, expected in expectations.items():
        services = client_factory(user_key).get("/api/v1/me").json()["client_services"]
        if expected is None:
            assert "brochures" not in services, user_key
        else:
            assert sorted(services["brochures"]) == expected, user_key


def test_content_of_another_clients_document_is_a_plain_404(client_factory, docs):
    other = client_factory("client_user_a").get(f"/api/v1/client-documents/{docs['b']['id']}/content")
    missing = client_factory("client_user_a").get(
        "/api/v1/client-documents/00000000-0000-0000-0000-000000000000/content"
    )
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()


def test_client_filter_cannot_widen_scope(client_factory, seeded, docs):
    resp = client_factory("client_user_a").get(
        "/api/v1/client-documents", params={"client_id": str(seeded["clients"]["b"].id)}
    )
    assert resp.status_code == 404


def test_eligible_user_can_view_and_download(client_factory, docs):
    c = client_factory("client_user_a")
    inline = c.get(f"/api/v1/client-documents/{docs['a']['id']}/content")
    assert inline.status_code == 200
    assert inline.content == _PDF
    assert inline.headers["content-type"] == "application/pdf"
    assert inline.headers["content-disposition"].startswith("inline;")
    assert inline.headers["x-content-type-options"] == "nosniff"
    assert inline.headers["cache-control"] == "private, no-store"
    # Route adds `sandbox`; the global middleware still enforces frame-ancestors.
    assert inline.headers["content-security-policy"] == "sandbox; frame-ancestors 'none'"
    download = c.get(f"/api/v1/client-documents/{docs['a']['id']}/content", params={"disposition": "attachment"})
    assert download.headers["content-disposition"].startswith("attachment;")
    assert 'filename="brochure.pdf"' in download.headers["content-disposition"]


def test_unauthenticated_requests_are_rejected(client_factory, docs):
    anon = client_factory(None)
    assert anon.get("/api/v1/client-documents").status_code == 401
    assert anon.get(f"/api/v1/client-documents/{docs['a']['id']}/content").status_code == 401
    assert anon.get("/api/v1/admin/client-documents").status_code == 401


def test_internal_bench_or_inactive_client_documents_are_never_visible(client_factory, seeded, docs):
    db = seeded["db"]
    seeded["clients"]["a"].is_active = False
    db.commit()
    try:
        assert _titles(client_factory("client_user_a").get("/api/v1/client-documents")) == set()
        assert client_factory("client_user_a").get(
            f"/api/v1/client-documents/{docs['a']['id']}/content"
        ).status_code == 404
    finally:
        seeded["clients"]["a"].is_active = True
        db.commit()


def test_dashboard_media_proxy_cannot_reach_client_documents(client_factory, seeded, docs, docs_settings):
    doc = seeded["db"].get(ClientDocument, __import__("uuid").UUID(docs["a"]["id"]))
    stored = Path(docs_settings.client_documents_dir) / doc.storage_object_name
    assert stored.is_file()
    # Same object name through the any-authenticated-user media route: never served.
    resp = client_factory("no_relationship").get(f"/api/v1/dashboard/media/{doc.storage_object_name}")
    assert resp.status_code == 404


def test_disabled_feature_hides_everything(client_factory, seeded, docs, docs_settings):
    docs_settings.client_documents_enabled = False
    try:
        assert client_factory("client_user_a").get("/api/v1/client-documents").status_code == 404
        assert "brochures" not in client_factory("client_user_a").get("/api/v1/me").json()["client_services"]
        assert client_factory("admin").get("/api/v1/admin/client-documents").status_code == 404
    finally:
        docs_settings.client_documents_enabled = True


# --------------------------------------------------------------------------- #
# Management permission boundary                                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("user_key", ["client_user_a", "manager_wide_a", "diji_cs_ab", "no_relationship"])
def test_customers_and_staff_without_manage_cannot_use_admin_routes(client_factory, seeded, docs, user_key):
    c = client_factory(user_key)
    doc_id = docs["a"]["id"]
    assert c.get("/api/v1/admin/client-documents").status_code == 403
    assert c.get(f"/api/v1/admin/client-documents/{doc_id}/content").status_code == 403
    assert _upload(c, seeded["clients"]["a"].id).status_code == 403
    assert c.patch(f"/api/v1/admin/client-documents/{doc_id}", json={"title": "x"}).status_code == 403
    assert c.put(
        f"/api/v1/admin/client-documents/{doc_id}/file",
        files={"file": ("x.pdf", io.BytesIO(_PDF), "application/pdf")},
    ).status_code == 403
    assert c.delete(f"/api/v1/admin/client-documents/{doc_id}").status_code == 403


def test_direct_manage_grant_enables_management_but_not_customer_reads(client_factory, seeded, docs):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    db.add(UserPermissionGrant(user_id=user.id, permission_key="client_documents.manage", reason="test"))
    db.commit()
    c = client_factory("no_relationship")
    assert c.get("/api/v1/admin/client-documents").status_code == 200
    # Managing documents never turns into customer-side visibility.
    assert _titles(c.get("/api/v1/client-documents")) == set()


def test_manage_key_is_directly_grantable_and_view_key_is_baseline(client_factory):
    body = client_factory("admin").get("/api/v1/admin/permission-catalogue").json()
    by_key = {p["key"]: p for p in body["permissions"]}
    assert by_key["client_documents.manage"]["directly_grantable"] is True
    assert by_key["client_documents.view"]["is_baseline"] is True
    assert by_key["client_documents.view"]["directly_grantable"] is False


# --------------------------------------------------------------------------- #
# Upload validation                                                           #
# --------------------------------------------------------------------------- #
def test_upload_rejects_non_pdf_and_truncated_pdf(client_factory, seeded, docs_settings):
    admin = client_factory("admin")
    for body in (_NOT_PDF, _TRUNCATED_PDF, b""):
        resp = _upload(admin, seeded["clients"]["a"].id, body=body, filename="looks-like.pdf")
        assert resp.status_code == 400, body
    assert seeded["db"].query(ClientDocument).count() == 0
    stored = Path(docs_settings.client_documents_dir)
    assert not stored.exists() or not any(stored.iterdir())


def test_upload_enforces_the_size_limit(client_factory, seeded, docs_settings):
    too_big = _PDF[:-6] + b" " * (docs_settings.client_document_max_bytes) + b"%%EOF\n"
    resp = _upload(client_factory("admin"), seeded["clients"]["a"].id, body=too_big)
    assert resp.status_code == 413
    assert seeded["db"].query(ClientDocument).count() == 0


def test_upload_requires_an_active_external_client_and_a_title(client_factory, seeded, docs_settings):
    admin = client_factory("admin")
    db = seeded["db"]
    seeded["clients"]["c"].is_internal_bench = True
    db.commit()
    try:
        assert _upload(admin, seeded["clients"]["c"].id).status_code == 404
    finally:
        seeded["clients"]["c"].is_internal_bench = False
        db.commit()
    assert _upload(admin, "00000000-0000-0000-0000-000000000000").status_code == 404
    assert _upload(admin, seeded["clients"]["a"].id, title="   ").status_code == 422


def test_upload_uses_a_server_generated_name_and_records_metadata(client_factory, seeded, docs, docs_settings):
    doc = seeded["db"].get(ClientDocument, __import__("uuid").UUID(docs["a"]["id"]))
    assert doc.storage_object_name.endswith(".pdf")
    assert "brochure" not in doc.storage_object_name
    assert doc.original_filename == "brochure.pdf"
    assert doc.size_bytes == len(_PDF)
    assert docs["a"]["client_name"] == "Acme Corp"
    assert docs["a"]["uploaded_by_label"]


def test_failed_storage_write_saves_nothing(client_factory, seeded, docs_settings, monkeypatch):
    from app.api.v1 import client_documents as module

    class Broken:
        def write(self, name, body):
            raise OSError("storage down")

    monkeypatch.setattr(module, "get_document_storage", lambda settings: Broken())
    resp = _upload(client_factory("admin"), seeded["clients"]["a"].id)
    assert resp.status_code == 503
    assert seeded["db"].query(ClientDocument).count() == 0


# --------------------------------------------------------------------------- #
# Edit / replace / delete lifecycle                                           #
# --------------------------------------------------------------------------- #
def test_metadata_update_is_audited(client_factory, seeded, docs):
    admin = client_factory("admin")
    resp = admin.patch(
        f"/api/v1/admin/client-documents/{docs['a']['id']}",
        json={"title": "Acme brochure 2027", "description": ""},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "Acme brochure 2027"
    assert resp.json()["description"] is None
    assert _titles(client_factory("client_user_a").get("/api/v1/client-documents")) == {"Acme brochure 2027"}
    actions = [e.action for e in seeded["db"].query(AuditEvent).all()]
    assert "client_document.updated" in actions


def test_replace_swaps_the_file_and_removes_the_old_object(client_factory, seeded, docs, docs_settings):
    db = seeded["db"]
    doc_id = __import__("uuid").UUID(docs["a"]["id"])
    old_object = db.get(ClientDocument, doc_id).storage_object_name
    resp = client_factory("admin").put(
        f"/api/v1/admin/client-documents/{doc_id}/file",
        files={"file": ("brochure-v2.pdf", io.BytesIO(_PDF_V2), "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    doc = db.get(ClientDocument, doc_id)
    db.refresh(doc)
    assert doc.storage_object_name != old_object
    assert doc.file_replaced_at is not None
    root = Path(docs_settings.client_documents_dir)
    assert not (root / old_object).exists()
    assert (root / doc.storage_object_name).read_bytes() == _PDF_V2
    content = client_factory("client_user_a").get(f"/api/v1/client-documents/{doc_id}/content")
    assert content.content == _PDF_V2


def test_rejected_replacement_leaves_the_original_untouched(client_factory, seeded, docs, docs_settings):
    db = seeded["db"]
    doc_id = __import__("uuid").UUID(docs["a"]["id"])
    before = db.get(ClientDocument, doc_id).storage_object_name
    resp = client_factory("admin").put(
        f"/api/v1/admin/client-documents/{doc_id}/file",
        files={"file": ("bad.pdf", io.BytesIO(_NOT_PDF), "application/pdf")},
    )
    assert resp.status_code == 400
    doc = db.get(ClientDocument, doc_id)
    db.refresh(doc)
    assert doc.storage_object_name == before
    assert client_factory("client_user_a").get(f"/api/v1/client-documents/{doc_id}/content").content == _PDF


def test_delete_soft_deletes_removes_the_file_and_hides_it(client_factory, seeded, docs, docs_settings):
    db = seeded["db"]
    doc_id = __import__("uuid").UUID(docs["a"]["id"])
    object_name = db.get(ClientDocument, doc_id).storage_object_name
    assert client_factory("admin").delete(f"/api/v1/admin/client-documents/{doc_id}").status_code == 204
    doc = db.get(ClientDocument, doc_id)
    db.refresh(doc)
    assert doc.deleted_at is not None  # row kept for the audit trail
    assert not (Path(docs_settings.client_documents_dir) / object_name).exists()
    c = client_factory("client_user_a")
    assert _titles(c.get("/api/v1/client-documents")) == set()
    assert c.get(f"/api/v1/client-documents/{doc_id}/content").status_code == 404
    assert client_factory("admin").delete(f"/api/v1/admin/client-documents/{doc_id}").status_code == 404


def test_failed_post_commit_cleanup_is_recorded_not_hidden(client_factory, seeded, docs, monkeypatch):
    from app.api.v1 import client_documents as module

    monkeypatch.setattr(module, "_delete_object_best_effort", lambda name, settings: False)
    assert client_factory("admin").delete(f"/api/v1/admin/client-documents/{docs['a']['id']}").status_code == 204
    actions = [e.action for e in seeded["db"].query(AuditEvent).all()]
    assert "client_document.deleted" in actions
    assert "client_document.storage_cleanup_failed" in actions


def test_every_admin_write_is_audited(client_factory, seeded, docs):
    admin = client_factory("admin")
    doc_id = docs["a"]["id"]
    admin.put(
        f"/api/v1/admin/client-documents/{doc_id}/file",
        files={"file": ("v2.pdf", io.BytesIO(_PDF_V2), "application/pdf")},
    )
    admin.delete(f"/api/v1/admin/client-documents/{doc_id}")
    actions = {e.action for e in seeded["db"].query(AuditEvent).all()}
    assert {"client_document.uploaded", "client_document.replaced", "client_document.deleted"} <= actions


def test_admin_list_filters_by_client_and_search(client_factory, seeded, docs):
    admin = client_factory("admin")
    by_client = admin.get("/api/v1/admin/client-documents", params={"client_id": str(seeded["clients"]["b"].id)})
    assert [d["title"] for d in by_client.json()["items"]] == ["Beta brochure"]
    searched = admin.get("/api/v1/admin/client-documents", params={"q": "acme"})
    assert [d["title"] for d in searched.json()["items"]] == ["Acme brochure"]
    assert searched.json()["total"] == 1


# --------------------------------------------------------------------------- #
# View-As                                                                     #
# --------------------------------------------------------------------------- #
def _view_as(admin_client, target_user_id):
    resp = admin_client.post("/api/v1/admin/view-as", json={"target_user_id": str(target_user_id), "reason": "QA"})
    assert resp.status_code == 201, resp.text
    return {"X-View-As-Session": resp.json()["session_key"]}


def test_view_as_shows_the_target_users_documents_and_blocks_admin_writes(client_factory, seeded, docs):
    admin = client_factory("admin")
    headers = _view_as(admin, seeded["users"]["client_user_a"].id)

    assert _titles(admin.get("/api/v1/client-documents", headers=headers)) == {"Acme brochure"}
    assert admin.get(f"/api/v1/client-documents/{docs['b']['id']}/content", headers=headers).status_code == 404
    me = admin.get("/api/v1/me", headers=headers).json()
    assert me["client_services"]["brochures"] == [str(seeded["clients"]["a"].id)]

    doc_id = docs["a"]["id"]
    assert _upload_with_headers(admin, seeded["clients"]["a"].id, headers).status_code == 403
    patched = admin.patch(f"/api/v1/admin/client-documents/{doc_id}", json={"title": "x"}, headers=headers)
    assert patched.status_code == 403
    assert admin.put(
        f"/api/v1/admin/client-documents/{doc_id}/file",
        files={"file": ("x.pdf", io.BytesIO(_PDF), "application/pdf")},
        headers=headers,
    ).status_code == 403
    assert admin.delete(f"/api/v1/admin/client-documents/{doc_id}", headers=headers).status_code == 403


def _upload_with_headers(c, client_id, headers):
    return c.post(
        "/api/v1/admin/client-documents",
        data={"client_id": str(client_id), "title": "x"},
        files={"file": ("x.pdf", io.BytesIO(_PDF), "application/pdf")},
        headers=headers,
    )


# --------------------------------------------------------------------------- #
# Migration safety                                                            #
# --------------------------------------------------------------------------- #
def test_settings_refuse_sharing_the_announcement_container():
    with pytest.raises(ValueError):
        Settings(
            content_storage_backend="azure",
            azure_storage_account_name="acct",
            azure_storage_container_name="portal-announcements",
            client_documents_container_name="portal-announcements",
        )
    ok = Settings(
        content_storage_backend="azure",
        azure_storage_account_name="acct",
        azure_storage_container_name="portal-announcements",
    )
    assert ok.client_documents_container_name == "portal-client-documents"


def test_document_client_picker_lists_only_active_external_clients(client_factory, seeded, docs_settings):
    db = seeded["db"]
    seeded["clients"]["c"].is_internal_bench = True
    db.commit()
    try:
        names = [c["name"] for c in client_factory("admin").get("/api/v1/admin/client-documents/clients").json()]
        assert names == ["Acme Corp", "Beta Logistics"]
    finally:
        seeded["clients"]["c"].is_internal_bench = False
        db.commit()
    assert client_factory("client_user_a").get("/api/v1/admin/client-documents/clients").status_code == 403


def test_manage_only_holder_can_pick_clients_without_access_permissions(client_factory, seeded, docs_settings):
    db = seeded["db"]
    user = seeded["users"]["no_relationship"]
    db.add(UserPermissionGrant(user_id=user.id, permission_key="client_documents.manage", reason="test"))
    db.commit()
    c = client_factory("no_relationship")
    assert c.get("/api/v1/admin/client-documents/clients").status_code == 200
    # ...and the boundary this deliberately avoids widening stays closed.
    assert c.get("/api/v1/admin/clients/lookup").status_code == 403
    assert c.get("/api/v1/admin/clients").status_code == 403
