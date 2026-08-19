"""
Local-development Content Management image storage (Gate 5 UAT
remediation). Pure filesystem-abstraction tests, no FastAPI app needed -
see tests/authorization/test_announcement_media.py for the endpoint-level
auth/lifecycle coverage.
"""
import pytest

from app.core.config import Settings
from app.services.content_storage import (
    ContentStorageError,
    delete_stored_media,
    is_stored_media_url,
    resolve_stored_media_path,
    save_upload,
)

_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
_JPEG_BYTES = b"\xff\xd8\xff" + b"\x00" * 32


def _settings(tmp_path) -> Settings:
    return Settings(announcement_media_dir=str(tmp_path / "media"), announcement_media_max_bytes=1024)


def test_save_upload_stores_a_real_image_and_returns_a_served_url(tmp_path):
    settings = _settings(tmp_path)
    url = save_upload(_PNG_BYTES, settings=settings)
    assert url.startswith("/api/v1/dashboard/media/")
    assert url.endswith(".png")


def test_save_upload_rejects_a_non_image(tmp_path):
    with pytest.raises(ContentStorageError):
        save_upload(b"not an image at all", settings=_settings(tmp_path))


def test_save_upload_rejects_oversized_bodies(tmp_path):
    settings = _settings(tmp_path)
    oversized = _PNG_BYTES + b"\x00" * settings.announcement_media_max_bytes
    with pytest.raises(ContentStorageError):
        save_upload(oversized, settings=settings)


def test_save_upload_ignores_a_client_supplied_filename_entirely(tmp_path):
    """save_upload only ever takes bytes - there is no filename parameter
    to trust in the first place, which is the actual safeguard."""
    settings = _settings(tmp_path)
    url = save_upload(_JPEG_BYTES, settings=settings)
    filename = url.rsplit("/", 1)[-1]
    assert filename != "not-a-real-name.jpg"
    assert len(filename) > 10  # a generated uuid4-based name, not something guessable


def test_is_stored_media_url_only_true_for_urls_this_store_issued(tmp_path):
    settings = _settings(tmp_path)
    stored_url = save_upload(_PNG_BYTES, settings=settings)
    assert is_stored_media_url(stored_url) is True
    assert is_stored_media_url("https://cdn.example.com/photo.jpg") is False
    assert is_stored_media_url("") is False


def test_resolve_stored_media_path_rejects_path_traversal(tmp_path):
    settings = _settings(tmp_path)
    save_upload(_PNG_BYTES, settings=settings)  # ensures the media dir exists
    assert resolve_stored_media_path("../../etc/passwd", settings=settings) is None
    assert resolve_stored_media_path("..\\..\\secrets.txt", settings=settings) is None
    assert resolve_stored_media_path("sub/dir/file.png", settings=settings) is None


def test_resolve_stored_media_path_returns_none_for_a_missing_file(tmp_path):
    settings = _settings(tmp_path)
    assert resolve_stored_media_path("nonexistent.png", settings=settings) is None


def test_delete_stored_media_removes_the_real_file(tmp_path):
    settings = _settings(tmp_path)
    url = save_upload(_PNG_BYTES, settings=settings)
    filename = url.rsplit("/", 1)[-1]
    assert resolve_stored_media_path(filename, settings=settings) is not None

    delete_stored_media(url, settings=settings)
    assert resolve_stored_media_path(filename, settings=settings) is None


def test_delete_stored_media_never_touches_an_external_url(tmp_path):
    """A no-op, not an error - delete_stored_media must never attempt to
    'delete' an externally-hosted https:// URL."""
    settings = _settings(tmp_path)
    delete_stored_media("https://cdn.example.com/photo.jpg", settings=settings)  # must not raise


def test_delete_stored_media_is_a_safe_noop_for_an_already_missing_file(tmp_path):
    settings = _settings(tmp_path)
    delete_stored_media("/api/v1/dashboard/media/never-existed.png", settings=settings)  # must not raise
