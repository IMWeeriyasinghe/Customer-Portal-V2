"""
Content Management image endpoints (Gate 5 UAT remediation): upload is
admin-only, serving is any-authenticated-user (matches the Dashboard's
own read access - portal-wide editorial content, not client-scoped), and
create/update/delete permission + sanitization + lifecycle cleanup.
"""
import io

from app.core.config import Settings, get_settings
from app.main import app

_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _settings_override(tmp_path) -> Settings:
    return Settings(announcement_media_dir=str(tmp_path / "media"))


def test_upload_requires_authentication(client_factory):
    client = client_factory(None)
    response = client.post(
        "/api/v1/admin/announcements/media", files={"file": ("photo.png", io.BytesIO(_PNG_BYTES), "image/png")}
    )
    assert response.status_code == 401


def test_upload_requires_portal_admin(client_factory):
    client = client_factory("client_user_a")
    response = client.post(
        "/api/v1/admin/announcements/media", files={"file": ("photo.png", io.BytesIO(_PNG_BYTES), "image/png")}
    )
    assert response.status_code == 403


def test_admin_can_upload_and_the_url_is_then_readable_by_any_authenticated_user(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        upload = admin.post(
            "/api/v1/admin/announcements/media", files={"file": ("photo.png", io.BytesIO(_PNG_BYTES), "image/png")}
        )
        assert upload.status_code == 201
        url = upload.json()["url"]
        assert url.startswith("/api/v1/dashboard/media/")

        # Any authenticated user - not just an admin - can load the image
        # once it's referenced by a real announcement, matching the
        # Dashboard's own portal-wide read access.
        non_admin = client_factory("client_user_a")
        served = non_admin.get(url)
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/png"
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_media_endpoint_requires_authentication(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        anon = client_factory(None)
        assert anon.get("/api/v1/dashboard/media/anything.png").status_code == 401
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_media_endpoint_rejects_path_traversal(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        response = admin.get("/api/v1/dashboard/media/..%2f..%2fsecrets.txt")
        assert response.status_code in (404, 400)
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_upload_rejects_a_non_image_file(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        response = admin.post(
            "/api/v1/admin/announcements/media",
            files={"file": ("notes.txt", io.BytesIO(b"just text"), "text/plain")},
        )
        assert response.status_code == 400
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_create_announcement_rejects_a_javascript_scheme_cta_url(client_factory):
    admin = client_factory("admin")
    response = admin.post(
        "/api/v1/admin/announcements",
        json={"title": "Test", "display_area": "News", "cta_url": "javascript:alert(1)"},
    )
    assert response.status_code == 422


def test_non_admin_cannot_create_update_or_delete_announcements(client_factory):
    client = client_factory("client_user_a")
    dummy_id = "00000000-0000-0000-0000-000000000000"
    create = client.post("/api/v1/admin/announcements", json={"title": "x", "display_area": "News"})
    update = client.patch(f"/api/v1/admin/announcements/{dummy_id}", json={"title": "x"})
    delete = client.delete(f"/api/v1/admin/announcements/{dummy_id}")
    assert create.status_code == 403
    assert update.status_code == 403
    assert delete.status_code == 403


def test_replacing_an_announcements_image_deletes_the_old_locally_stored_file(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        upload = admin.post(
            "/api/v1/admin/announcements/media", files={"file": ("photo.png", io.BytesIO(_PNG_BYTES), "image/png")}
        )
        old_url = upload.json()["url"]

        created = admin.post(
            "/api/v1/admin/announcements",
            json={"title": "Test", "display_area": "News", "image_url": old_url},
        ).json()

        assert admin.get(old_url).status_code == 200

        admin.patch(f"/api/v1/admin/announcements/{created['id']}", json={"image_url": "https://cdn.example.com/other.jpg"})

        # The old locally-stored file must now be gone (cleaned up because
        # image_url changed away from it), while an external URL is never
        # touched by this cleanup (nothing to assert there - it's just
        # never attempted).
        assert admin.get(old_url).status_code == 404
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_deleting_an_announcement_removes_its_locally_stored_image(client_factory, tmp_path):
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        upload = admin.post(
            "/api/v1/admin/announcements/media", files={"file": ("photo.png", io.BytesIO(_PNG_BYTES), "image/png")}
        )
        url = upload.json()["url"]
        created = admin.post(
            "/api/v1/admin/announcements",
            json={"title": "Test", "display_area": "News", "image_url": url},
        ).json()

        admin.delete(f"/api/v1/admin/announcements/{created['id']}")

        assert admin.get(url).status_code == 404
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_deactivating_an_announcement_does_not_delete_its_image(client_factory, tmp_path):
    """Only a hard delete of the announcement row cleans up its image -
    deactivating (is_active=False) leaves the file in place since the row
    still exists and could reference it again."""
    app.dependency_overrides[get_settings] = lambda: _settings_override(tmp_path)
    try:
        admin = client_factory("admin")
        upload = admin.post(
            "/api/v1/admin/announcements/media", files={"file": ("photo.png", io.BytesIO(_PNG_BYTES), "image/png")}
        )
        url = upload.json()["url"]
        created = admin.post(
            "/api/v1/admin/announcements",
            json={"title": "Test", "display_area": "News", "image_url": url},
        ).json()

        admin.patch(f"/api/v1/admin/announcements/{created['id']}", json={"is_active": False})

        assert admin.get(url).status_code == 200
    finally:
        app.dependency_overrides.pop(get_settings, None)
