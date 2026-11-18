"""
Azure Blob Storage content-storage backend (app/services/content_storage.py
AzureBlobContentStorage). azure-storage-blob's client classes are fully
mocked here - no real network call, no real storage account - proving only
that this repo's abstraction calls the SDK correctly and never touches an
account key/connection string/SAS URL.
"""
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.services import content_storage


@pytest.fixture(autouse=True)
def _clear_azure_storage_cache():
    """The module caches one client per (account, container) - clear it
    between tests so each test's MagicMock substitution actually takes
    effect instead of reusing a previous test's cached client."""
    content_storage._cached_azure_storage.cache_clear()
    yield
    content_storage._cached_azure_storage.cache_clear()


def _azure_settings() -> Settings:
    return Settings(
        content_storage_backend="azure",
        azure_storage_account_name="stdtnextportaldev",
        azure_storage_container_name="portal-announcements",
    )


def _install_fake_blob_sdk(monkeypatch):
    fake_container = MagicMock()
    fake_service = MagicMock()
    fake_service.get_container_client.return_value = fake_container
    fake_blob_service_client_cls = MagicMock(return_value=fake_service)
    fake_credential_cls = MagicMock()

    monkeypatch.setattr("azure.storage.blob.BlobServiceClient", fake_blob_service_client_cls)
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", fake_credential_cls)
    return fake_blob_service_client_cls, fake_credential_cls, fake_container


def test_azure_backend_authenticates_with_default_azure_credential_only(monkeypatch):
    fake_blob_service_client_cls, fake_credential_cls, _ = _install_fake_blob_sdk(monkeypatch)

    content_storage.get_storage(_azure_settings())

    fake_credential_cls.assert_called_once_with()
    _, kwargs = fake_blob_service_client_cls.call_args
    assert kwargs["account_url"] == "https://stdtnextportaldev.blob.core.windows.net"
    assert "connection_string" not in kwargs
    assert "account_key" not in kwargs
    assert "credential" in kwargs
    assert kwargs["credential"] is fake_credential_cls.return_value


def test_save_upload_writes_through_to_the_blob_container(monkeypatch):
    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

    url = content_storage.save_upload(png_bytes, settings=_azure_settings())

    assert url.startswith(content_storage.MEDIA_URL_PREFIX)
    fake_container.upload_blob.assert_called_once()
    _, kwargs = fake_container.upload_blob.call_args
    assert kwargs["data"] == png_bytes
    assert kwargs["overwrite"] is True


def test_read_stored_media_downloads_from_blob(monkeypatch):
    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)
    fake_container.download_blob.return_value.readall.return_value = b"file-bytes"

    body = content_storage.read_stored_media("some-object.png", settings=_azure_settings())

    assert body == b"file-bytes"
    fake_container.download_blob.assert_called_once_with("some-object.png")


def test_read_stored_media_returns_none_for_missing_blob(monkeypatch):
    from azure.core.exceptions import ResourceNotFoundError

    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)
    fake_container.download_blob.side_effect = ResourceNotFoundError("not found")

    assert content_storage.read_stored_media("missing.png", settings=_azure_settings()) is None


def test_read_stored_media_rejects_path_traversal_before_touching_the_sdk(monkeypatch):
    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)

    assert content_storage.read_stored_media("../secrets.txt", settings=_azure_settings()) is None
    fake_container.download_blob.assert_not_called()


def test_delete_stored_media_deletes_the_blob(monkeypatch):
    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)
    url = f"{content_storage.MEDIA_URL_PREFIX}some-object.png"

    content_storage.delete_stored_media(url, settings=_azure_settings())

    fake_container.delete_blob.assert_called_once_with("some-object.png")


def test_delete_stored_media_is_a_noop_for_a_missing_blob(monkeypatch):
    from azure.core.exceptions import ResourceNotFoundError

    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)
    fake_container.delete_blob.side_effect = ResourceNotFoundError("not found")
    url = f"{content_storage.MEDIA_URL_PREFIX}never-existed.png"

    content_storage.delete_stored_media(url, settings=_azure_settings())  # must not raise


def test_delete_stored_media_never_touches_an_external_url_on_azure_backend(monkeypatch):
    _, _, fake_container = _install_fake_blob_sdk(monkeypatch)

    content_storage.delete_stored_media("https://cdn.example.com/photo.jpg", settings=_azure_settings())

    fake_container.delete_blob.assert_not_called()


def test_document_storage_uses_its_own_container_with_dev_style_environment(monkeypatch):
    """v2.17.2 regression: with CLIENT_DOCUMENTS_CONTAINER_NAME set in the
    process environment (as on every App Service), building the document
    store re-validated a fresh Settings() whose announcement container had
    been overwritten with the document container -> ValidationError -> every
    Dev upload returned 503."""
    monkeypatch.setenv("CONTENT_STORAGE_BACKEND", "azure")
    monkeypatch.setenv("AZURE_STORAGE_ACCOUNT_NAME", "stdtnextportaldev")
    monkeypatch.setenv("AZURE_STORAGE_CONTAINER_NAME", "portal-announcements")
    monkeypatch.setenv("CLIENT_DOCUMENTS_CONTAINER_NAME", "portal-client-documents")
    fake_service_cls, _, _ = _install_fake_blob_sdk(monkeypatch)
    settings = Settings(
        content_storage_backend="azure",
        azure_storage_account_name="stdtnextportaldev",
        azure_storage_container_name="portal-announcements",
        client_documents_container_name="portal-client-documents",
    )

    content_storage.get_document_storage(settings)
    content_storage.get_storage(settings)

    containers = [c.args[0] for c in fake_service_cls.return_value.get_container_client.call_args_list]
    assert containers == ["portal-client-documents", "portal-announcements"]
