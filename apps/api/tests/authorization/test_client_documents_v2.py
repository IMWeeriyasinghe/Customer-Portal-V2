"""
Brochures & Documents — audience + resource_type (v2.26.0).

Covers: all_clients visibility to users regardless of client relationships,
client_specific isolation unchanged, external_link creation and validation,
HTTPS-only URL enforcement, unsafe-scheme rejection, all_clients access for
users with zero client relationships, PDF content endpoint rejects external_link
documents, audience filter on admin list, PATCH updates audience and external_url.
"""
import io

import pytest

from app.core.config import Settings, get_settings
from app.main import app

_PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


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


def _upload_file(c, client_id, *, title="Brochure", audience="client_specific"):
    return c.post(
        "/api/v1/admin/client-documents",
        data={
            "client_id": str(client_id),
            "title": title,
            "audience": audience,
            "resource_type": "uploaded_file",
        },
        files={"file": ("doc.pdf", io.BytesIO(_PDF), "application/pdf")},
    )


def _add_link(c, *, client_id=None, title="External resource", audience="all_clients", url="https://example.com/doc"):
    data = {"title": title, "audience": audience, "resource_type": "external_link", "external_url": url}
    if client_id:
        data["client_id"] = str(client_id)
    return c.post("/api/v1/admin/client-documents", data=data)


def _titles(resp) -> set[str]:
    return {d["title"] for group in resp.json() for d in group["documents"]}


# --------------------------------------------------------------------------- #
# all_clients: visibility                                                      #
# --------------------------------------------------------------------------- #
class TestAllClientsVisibility:
    def test_all_clients_doc_visible_to_user_with_no_client_relationships(
        self, client_factory, seeded, docs_settings
    ):
        admin = client_factory("admin")
        r = _add_link(admin, title="Shared resource", audience="all_clients")
        assert r.status_code == 201, r.text
        assert r.json()["audience"] == "all_clients"
        assert r.json()["client_id"] is None

        resp = client_factory("no_relationship").get("/api/v1/client-documents")
        assert resp.status_code == 200
        assert "Shared resource" in _titles(resp)

    def test_all_clients_doc_visible_to_client_specific_user(
        self, client_factory, seeded, docs_settings
    ):
        admin = client_factory("admin")
        r = _add_link(admin, title="All-users link")
        assert r.status_code == 201

        resp = client_factory("client_user_a").get("/api/v1/client-documents")
        assert resp.status_code == 200
        assert "All-users link" in _titles(resp)

    def test_all_clients_group_has_null_client_id(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, title="Global doc")
        assert r.status_code == 201

        resp = client_factory("no_relationship").get("/api/v1/client-documents")
        groups = resp.json()
        all_clients_group = next((g for g in groups if g["client_id"] is None), None)
        assert all_clients_group is not None
        assert all_clients_group["client_name"] == "All Clients"
        assert any(d["title"] == "Global doc" for d in all_clients_group["documents"])

    def test_client_specific_doc_still_isolated(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _upload_file(admin, seeded["clients"]["a"].id, title="A-only doc", audience="client_specific")
        assert r.status_code == 201

        # client_user_a sees it; no_relationship does not
        assert "A-only doc" in _titles(client_factory("client_user_a").get("/api/v1/client-documents"))
        assert "A-only doc" not in _titles(client_factory("no_relationship").get("/api/v1/client-documents"))

    def test_all_clients_doc_returned_in_audience_field(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, title="Check audience field")
        assert r.status_code == 201
        resp = client_factory("client_user_a").get("/api/v1/client-documents")
        all_docs = [d for g in resp.json() for d in g["documents"] if d["title"] == "Check audience field"]
        assert all_docs
        assert all_docs[0]["audience"] == "all_clients"


# --------------------------------------------------------------------------- #
# external_link: resource_type                                                 #
# --------------------------------------------------------------------------- #
class TestExternalLink:
    def test_external_link_has_correct_fields(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(
            admin,
            client_id=seeded["clients"]["a"].id,
            title="Partner page",
            audience="client_specific",
            url="https://partner.example.com/page",
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["resource_type"] == "external_link"
        assert body["external_url"] == "https://partner.example.com/page"
        assert body["original_filename"] is None
        assert body["size_bytes"] is None
        assert body["sha256"] is None

    def test_external_link_appears_in_client_list(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        _add_link(
            admin,
            client_id=seeded["clients"]["a"].id,
            title="Partner page",
            audience="client_specific",
            url="https://partner.example.com",
        )
        resp = client_factory("client_user_a").get("/api/v1/client-documents")
        all_docs = [d for g in resp.json() for d in g["documents"] if d["title"] == "Partner page"]
        assert all_docs
        assert all_docs[0]["resource_type"] == "external_link"
        assert all_docs[0]["external_url"] == "https://partner.example.com"

    def test_content_endpoint_rejects_external_link(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(
            admin,
            client_id=seeded["clients"]["a"].id,
            audience="client_specific",
            url="https://example.com",
        )
        assert r.status_code == 201
        doc_id = r.json()["id"]
        resp = client_factory("client_user_a").get(f"/api/v1/client-documents/{doc_id}/content")
        assert resp.status_code == 400

    def test_admin_content_endpoint_rejects_external_link(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url="https://example.com")
        assert r.status_code == 201
        doc_id = r.json()["id"]
        resp = admin.get(f"/api/v1/admin/client-documents/{doc_id}/content")
        assert resp.status_code == 400

    def test_replace_file_on_external_link_rejected(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url="https://example.com")
        assert r.status_code == 201
        doc_id = r.json()["id"]
        resp = admin.put(
            f"/api/v1/admin/client-documents/{doc_id}/file",
            files={"file": ("x.pdf", io.BytesIO(_PDF), "application/pdf")},
        )
        assert resp.status_code == 400


# --------------------------------------------------------------------------- #
# URL validation                                                               #
# --------------------------------------------------------------------------- #
class TestUrlValidation:
    @pytest.mark.parametrize("url", [
        "https://example.com",
        "https://example.com/path/to/resource?query=1",
        "https://subdomain.example.co.uk/doc.pdf",
    ])
    def test_valid_https_urls_accepted(self, client_factory, seeded, docs_settings, url):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url=url)
        assert r.status_code == 201, f"Expected 201 for {url}: {r.text}"

    @pytest.mark.parametrize("url", [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "ftp://example.com/file",
        "http://example.com",           # HTTP not HTTPS
        "vbscript:alert(1)",
        "not-a-url",
        "",
    ])
    def test_unsafe_or_non_https_urls_rejected(self, client_factory, seeded, docs_settings, url):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url=url)
        assert r.status_code == 422, f"Expected 422 for url={url!r}: {r.text}"

    def test_url_too_long_rejected(self, client_factory, seeded, docs_settings):
        long_url = "https://example.com/" + "a" * 2050
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url=long_url)
        assert r.status_code == 422

    def test_external_url_can_be_updated(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url="https://old.example.com")
        assert r.status_code == 201
        doc_id = r.json()["id"]
        resp = admin.patch(
            f"/api/v1/admin/client-documents/{doc_id}",
            json={"external_url": "https://new.example.com/updated"},
        )
        assert resp.status_code == 200
        assert resp.json()["external_url"] == "https://new.example.com/updated"

    def test_external_url_cannot_be_set_to_http(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url="https://example.com")
        assert r.status_code == 201
        doc_id = r.json()["id"]
        resp = admin.patch(
            f"/api/v1/admin/client-documents/{doc_id}",
            json={"external_url": "http://insecure.example.com"},
        )
        assert resp.status_code == 422


# --------------------------------------------------------------------------- #
# Admin: audience filter + create all_clients uploaded_file                   #
# --------------------------------------------------------------------------- #
class TestAdminAudienceFilter:
    def test_audience_filter_returns_only_matching_docs(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        _upload_file(admin, seeded["clients"]["a"].id, title="Client doc", audience="client_specific")
        _add_link(admin, title="All-clients link", audience="all_clients")

        specific = admin.get("/api/v1/admin/client-documents", params={"audience": "client_specific"})
        assert specific.status_code == 200
        titles = {item["title"] for item in specific.json()["items"]}
        assert "Client doc" in titles
        assert "All-clients link" not in titles

        all_c = admin.get("/api/v1/admin/client-documents", params={"audience": "all_clients"})
        assert all_c.status_code == 200
        titles_all = {item["title"] for item in all_c.json()["items"]}
        assert "All-clients link" in titles_all
        assert "Client doc" not in titles_all

    def test_all_clients_uploaded_file_has_null_client_id(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = admin.post(
            "/api/v1/admin/client-documents",
            data={"title": "Global PDF", "audience": "all_clients", "resource_type": "uploaded_file"},
            files={"file": ("global.pdf", io.BytesIO(_PDF), "application/pdf")},
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["audience"] == "all_clients"
        assert body["client_id"] is None
        assert body["resource_type"] == "uploaded_file"
        assert body["sha256"] is not None

    def test_client_specific_requires_client_id(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = admin.post(
            "/api/v1/admin/client-documents",
            data={"title": "Missing client", "audience": "client_specific", "resource_type": "uploaded_file"},
            files={"file": ("x.pdf", io.BytesIO(_PDF), "application/pdf")},
        )
        assert r.status_code == 422

    def test_external_link_requires_url(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = admin.post(
            "/api/v1/admin/client-documents",
            data={"title": "No URL", "audience": "all_clients", "resource_type": "external_link"},
        )
        assert r.status_code == 422


# --------------------------------------------------------------------------- #
# PATCH: audience transition                                                   #
# --------------------------------------------------------------------------- #
class TestAudiencePatch:
    def test_switch_to_all_clients_clears_client_id(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _upload_file(admin, seeded["clients"]["a"].id, title="Switching doc", audience="client_specific")
        assert r.status_code == 201
        doc_id = r.json()["id"]

        resp = admin.patch(
            f"/api/v1/admin/client-documents/{doc_id}",
            json={"audience": "all_clients"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["audience"] == "all_clients"
        assert body["client_id"] is None

    def test_switch_to_client_specific_requires_client_id(self, client_factory, seeded, docs_settings):
        admin = client_factory("admin")
        r = _add_link(admin, audience="all_clients", url="https://example.com")
        assert r.status_code == 201
        doc_id = r.json()["id"]

        resp = admin.patch(f"/api/v1/admin/client-documents/{doc_id}", json={"audience": "client_specific"})
        assert resp.status_code == 422


# --------------------------------------------------------------------------- #
# all_clients content access                                                   #
# --------------------------------------------------------------------------- #
class TestAllClientsContent:
    def test_no_relationship_user_can_read_all_clients_uploaded_file(
        self, client_factory, seeded, docs_settings
    ):
        admin = client_factory("admin")
        r = admin.post(
            "/api/v1/admin/client-documents",
            data={"title": "Global PDF", "audience": "all_clients", "resource_type": "uploaded_file"},
            files={"file": ("global.pdf", io.BytesIO(_PDF), "application/pdf")},
        )
        assert r.status_code == 201
        doc_id = r.json()["id"]

        resp = client_factory("no_relationship").get(f"/api/v1/client-documents/{doc_id}/content")
        assert resp.status_code == 200
        assert resp.content == _PDF

    def test_unauthenticated_user_cannot_read_all_clients_doc(
        self, client_factory, seeded, docs_settings
    ):
        admin = client_factory("admin")
        r = admin.post(
            "/api/v1/admin/client-documents",
            data={"title": "Global PDF 2", "audience": "all_clients", "resource_type": "uploaded_file"},
            files={"file": ("g.pdf", io.BytesIO(_PDF), "application/pdf")},
        )
        assert r.status_code == 201
        doc_id = r.json()["id"]

        resp = client_factory(None).get(f"/api/v1/client-documents/{doc_id}/content")
        assert resp.status_code == 401
