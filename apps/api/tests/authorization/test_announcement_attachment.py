"""
PDF-only announcement attachment (UAT remediation round 2, item 4): real
magic-header + trailer validation (not extension-trusting), authenticated
download with the real display name, lifecycle cleanup on replace/delete,
DOCX explicitly rejected (not weakly accepted).
"""
import io

from app.core.config import Settings, get_settings
from app.main import app

_REAL_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
_FAKE_PDF_BYTES = b"just some bytes claiming to be a pdf"
_ZIP_BYTES = b"PK\x03\x04" + b"\x00" * 32  # a real ZIP signature, but not a validated DOCX


def _settings_override(tmp_path) -> Settings:
    return Settings(announcement_media_dir=str(tmp_path / "media"))


def test_upload_accepts_a_real_pdf(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        response = admin.post(
            "/api/v1/admin/announcements/attachment",
            files={"file": ("policy.pdf", io.BytesIO(_REAL_PDF_BYTES), "application/pdf")},
        )
        assert response.status_code == 201
        body = response.json()
        assert body["url"].startswith("/api/v1/dashboard/media/")
        assert body["name"] == "policy.pdf"
        assert body["mime"] == "application/pdf"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_upload_rejects_a_file_that_only_claims_to_be_a_pdf(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        response = admin.post(
            "/api/v1/admin/announcements/attachment",
            files={"file": ("fake.pdf", io.BytesIO(_FAKE_PDF_BYTES), "application/pdf")},
        )
        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_upload_rejects_a_docx_style_zip_even_with_a_docx_extension(client_factory, tmp_path):
    """DOCX is explicitly deferred, not weakly accepted via a bare ZIP signature."""
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        response = admin.post(
            "/api/v1/admin/announcements/attachment",
            files={
                "file": (
                    "report.docx",
                    io.BytesIO(_ZIP_BYTES),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_upload_requires_portal_admin(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        client = client_factory("client_user_a")
        response = client.post(
            "/api/v1/admin/announcements/attachment",
            files={"file": ("policy.pdf", io.BytesIO(_REAL_PDF_BYTES), "application/pdf")},
        )
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_download_requires_authentication_and_serves_the_real_display_name(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        upload = admin.post(
            "/api/v1/admin/announcements/attachment",
            files={"file": ("policy.pdf", io.BytesIO(_REAL_PDF_BYTES), "application/pdf")},
        ).json()

        created = admin.post(
            "/api/v1/admin/announcements",
            json={
                "title": "Test", "display_area": "News",
                "attachment_url": upload["url"], "attachment_name": "policy.pdf",
                "attachment_mime": "application/pdf",
            },
        ).json()

        anon = client_factory(None)
        assert anon.get(f"/api/v1/dashboard/announcements/{created['id']}/attachment").status_code == 401

        non_admin = client_factory("client_user_a")
        downloaded = non_admin.get(f"/api/v1/dashboard/announcements/{created['id']}/attachment")
        assert downloaded.status_code == 200
        assert downloaded.content == _REAL_PDF_BYTES
        assert 'filename="policy.pdf"' in downloaded.headers["content-disposition"]
        assert downloaded.headers["x-content-type-options"] == "nosniff"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_replacing_the_attachment_deletes_the_old_locally_stored_file(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        old_upload = admin.post(
            "/api/v1/admin/announcements/attachment",
            files={"file": ("old.pdf", io.BytesIO(_REAL_PDF_BYTES), "application/pdf")},
        ).json()
        created = admin.post(
            "/api/v1/admin/announcements",
            json={"title": "Test", "display_area": "News", "attachment_url": old_upload["url"]},
        ).json()

        assert admin.get(old_upload["url"]).status_code == 200

        admin.patch(
            f"/api/v1/admin/announcements/{created['id']}",
            json={"attachment_url": "https://example.com/external.pdf"},
        )

        assert admin.get(old_upload["url"]).status_code == 404
    finally:
        app.dependency_overrides.pop(get_settings, None)
