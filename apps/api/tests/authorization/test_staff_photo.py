"""Employee photo proxy: scope-checked, never leaks the raw upstream URL, never crashes on a bad photo_url."""
from typing import ClassVar


def test_returns_404_when_employee_has_no_photo_url(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    client = client_factory("client_user_a")
    response = client.get(f"/api/v1/staff/{emp.id}/photo")
    assert response.status_code == 404


def test_returns_404_for_out_of_scope_employee_not_500(client_factory, seeded):
    """Same 'not found' treatment as every other out-of-scope staff field (FLOW.md §13 case 12)."""
    out_of_scope_employee = seeded["employees"]["c1"]
    client = client_factory("client_user_a")
    response = client.get(f"/api/v1/staff/{out_of_scope_employee.id}/photo")
    assert response.status_code == 404


def test_requires_authentication(client_factory, seeded):
    emp = seeded["employees"]["a1"]
    client = client_factory(None)
    assert client.get(f"/api/v1/staff/{emp.id}/photo").status_code == 401


def test_streams_the_photo_when_configured(client_factory, seeded, monkeypatch):
    from app.api.v1 import staff as staff_router

    emp = seeded["employees"]["a1"]
    emp.photo_url = "https://bamboo.example/photo.jpg"
    seeded["db"].commit()

    class FakeUpstreamResponse:
        content: ClassVar[bytes] = b"\xff\xd8\xff\xe0fake-jpeg-bytes"
        headers: ClassVar[dict] = {"content-type": "image/jpeg"}

        def raise_for_status(self):
            return None

    monkeypatch.setattr(staff_router.httpx, "get", lambda *a, **k: FakeUpstreamResponse())

    client = client_factory("client_user_a")
    response = client.get(f"/api/v1/staff/{emp.id}/photo")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content == b"\xff\xd8\xff\xe0fake-jpeg-bytes"
    assert "max-age" in response.headers.get("cache-control", "")


def test_sniffs_the_real_content_type_when_upstream_sends_octet_stream(client_factory, seeded, monkeypatch):
    """BambooHR's own CDN serves photos as application/octet-stream (confirmed live) - must not be rejected."""
    from app.api.v1 import staff as staff_router

    emp = seeded["employees"]["a1"]
    emp.photo_url = "https://bamboo.example/photo.jpg"
    seeded["db"].commit()

    class FakeUpstreamResponse:
        content: ClassVar[bytes] = b"\xff\xd8\xff\xe0real-jpeg-bytes"
        headers: ClassVar[dict] = {"content-type": "application/octet-stream"}

        def raise_for_status(self):
            return None

    monkeypatch.setattr(staff_router.httpx, "get", lambda *a, **k: FakeUpstreamResponse())

    client = client_factory("client_user_a")
    response = client.get(f"/api/v1/staff/{emp.id}/photo")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"


def test_rejects_a_non_image_upstream_response(client_factory, seeded, monkeypatch):
    from app.api.v1 import staff as staff_router

    emp = seeded["employees"]["a1"]
    emp.photo_url = "https://bamboo.example/not-an-image"
    seeded["db"].commit()

    class FakeUpstreamResponse:
        content: ClassVar[bytes] = b"<html>not a photo</html>"
        headers: ClassVar[dict] = {"content-type": "text/html"}

        def raise_for_status(self):
            return None

    monkeypatch.setattr(staff_router.httpx, "get", lambda *a, **k: FakeUpstreamResponse())

    client = client_factory("client_user_a")
    response = client.get(f"/api/v1/staff/{emp.id}/photo")
    assert response.status_code == 404


def test_upstream_fetch_failure_is_a_clean_404_not_a_crash(client_factory, seeded, monkeypatch):
    from app.api.v1 import staff as staff_router

    emp = seeded["employees"]["a1"]
    emp.photo_url = "https://bamboo.example/photo.jpg"
    seeded["db"].commit()

    def raise_error(*args, **kwargs):
        raise staff_router.httpx.ConnectError("boom")

    monkeypatch.setattr(staff_router.httpx, "get", raise_error)

    client = client_factory("client_user_a")
    response = client.get(f"/api/v1/staff/{emp.id}/photo")
    assert response.status_code == 404
