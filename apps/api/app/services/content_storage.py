"""
Announcement media/attachment storage, behind a small backend-agnostic
abstraction (Gate 5 UAT remediation, extended for Azure deployability).
`save_upload`/`save_raw`/`delete_stored_media`/`read_stored_media`/
`is_stored_media_url` are the only surface a caller needs (app/api/v1/
admin.py, app/api/v1/dashboard.py) - which of the two backends actually
does the work is selected once, by Settings.content_storage_backend, and
callers never know or care which one is active.

Design constraints (unchanged from the original local-only version):
- never store raw image bytes/base64 in SQL - only a served app URL string
  (MEDIA_URL_PREFIX + generated object name) on the PortalAnnouncement row,
  never a temporary/SAS blob URL;
- validate the actual bytes (magic-number sniffing, never a client-
  supplied Content-Type or filename) and enforce a size cap;
- generate the stored object name ourselves - a client-supplied filename is
  never trusted or reused;
- deletion/read of a local file is guarded against path traversal and
  against ever touching anything outside the configured media directory,
  and never attempts to "delete"/serve an externally-hosted https:// URL;
- Azure Blob Storage auth is always DefaultAzureCredential (the App
  Service's system-assigned managed identity) - never an account key or
  connection string, so none can leak into config, logs, or the database.
"""
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import Settings
from app.services.image_sniff import (
    ALLOWED_IMAGE_CONTENT_TYPES,
    extension_for_content_type,
    sniff_image_content_type,
)

# Public URL prefix these files are served under (app/api/v1/dashboard.py
# exposes GET /api/v1/dashboard/media/{filename} to any authenticated
# user - the same audience as the Dashboard content itself, matching
# instruction: "follow the intended access policy", not an unrestricted
# static mount, and not a raw blob URL handed to the client either way).
MEDIA_URL_PREFIX = "/api/v1/dashboard/media/"


class ContentStorageError(ValueError):
    """Raised for any rejected upload (bad format, too large) or invalid delete target."""


class ObjectStorage(Protocol):
    """Backend surface a ContentStorage implementation must provide. Object
    names are always the server-generated `{uuid4}{ext}` names this module
    itself creates - never a client-supplied path."""

    def write(self, object_name: str, body: bytes) -> None: ...

    def read(self, object_name: str) -> bytes | None:
        """Returns the object's bytes, or None if it doesn't exist."""
        ...

    def delete(self, object_name: str) -> None:
        """Best-effort delete; a no-op (not an error) if the object doesn't exist."""
        ...


def _valid_object_name(name: str) -> bool:
    """Path-traversal guard shared by every backend: a stored object name
    is always a single flat filename, never a path."""
    return bool(name) and "/" not in name and "\\" not in name and ".." not in name


class LocalContentStorage:
    """Local-dev/UAT filesystem backend - the original, unchanged on-disk behavior."""

    def __init__(self, settings: Settings, root: str | None = None) -> None:
        self._settings = settings
        self._root_dir = root

    def _root(self) -> Path:
        root = Path(self._root_dir or self._settings.announcement_media_dir)
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _resolve(self, object_name: str) -> Path | None:
        if not _valid_object_name(object_name):
            return None
        root = self._root().resolve()
        candidate = (root / object_name).resolve()
        if candidate.parent != root:
            return None
        return candidate

    def write(self, object_name: str, body: bytes) -> None:
        (self._root() / object_name).write_bytes(body)

    def read(self, object_name: str) -> bytes | None:
        path = self._resolve(object_name)
        if path is None or not path.is_file():
            return None
        return path.read_bytes()

    def delete(self, object_name: str) -> None:
        path = self._resolve(object_name)
        if path is not None:
            path.unlink(missing_ok=True)


class AzureBlobContentStorage:
    """
    Azure Blob Storage backend. Auth is always DefaultAzureCredential (the
    App Service's system-assigned managed identity) - never an account key
    or connection string. The Azure administrator must grant that identity
    the "Storage Blob Data Contributor" role on the storage account (see
    the deployment doc/final report; this module cannot grant it itself).
    """

    def __init__(self, settings: Settings | None = None, *, account_name: str | None = None,
                 container_name: str | None = None) -> None:
        account_name = account_name or settings.azure_storage_account_name
        container_name = container_name or settings.azure_storage_container_name
        # Imported lazily so azure-storage-blob/-identity are only ever
        # touched when the azure backend is actually selected - local dev
        # never needs a real network client constructed.
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient

        account_url = f"https://{account_name}.blob.core.windows.net"
        credential = DefaultAzureCredential()
        service_client = BlobServiceClient(account_url=account_url, credential=credential)
        self._container = service_client.get_container_client(container_name)

    def write(self, object_name: str, body: bytes) -> None:
        self._container.upload_blob(name=object_name, data=body, overwrite=True)

    def read(self, object_name: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError

        if not _valid_object_name(object_name):
            return None
        try:
            downloader = self._container.download_blob(object_name)
        except ResourceNotFoundError:
            return None
        return downloader.readall()

    def delete(self, object_name: str) -> None:
        from azure.core.exceptions import ResourceNotFoundError

        if not _valid_object_name(object_name):
            return
        try:
            self._container.delete_blob(object_name)
        except ResourceNotFoundError:
            pass


@lru_cache(maxsize=4)
def _cached_azure_storage(account_name: str, container_name: str) -> AzureBlobContentStorage:
    """
    One BlobServiceClient/ContainerClient per (account, container) for the
    life of the process, not one per request - DefaultAzureCredential
    already caches/refreshes its own token, but there's no reason to pay
    the client-construction cost on every upload/download/delete call.

    Deliberately takes the names directly instead of building a Settings():
    a fresh Settings() re-reads the process environment, and for the
    document container that made azure_storage_container_name equal
    CLIENT_DOCUMENTS_CONTAINER_NAME, tripping the "must differ" validator -
    every Dev document upload returned 503 (v2.17.2 fix).
    """
    return AzureBlobContentStorage(account_name=account_name, container_name=container_name)


def get_storage(settings: Settings) -> ObjectStorage:
    """Selects the configured backend. Local storage is intentionally not
    cached across calls - it's just a Path, cheap to construct - so tests
    can freely vary announcement_media_dir per-Settings instance."""
    if settings.content_storage_backend == "azure":
        return _cached_azure_storage(settings.azure_storage_account_name, settings.azure_storage_container_name)
    return LocalContentStorage(settings)


def get_document_storage(settings: Settings) -> ObjectStorage:
    """
    The Client Services document store (v2.16.0) - deliberately NOT the
    announcement store above: its own Azure container (same storage account,
    same managed identity) or its own local directory. Nothing here is ever
    reachable through MEDIA_URL_PREFIX; client documents are only streamed by
    the authorization-checked /client-documents endpoints.
    """
    if settings.content_storage_backend == "azure":
        return _cached_azure_storage(settings.azure_storage_account_name, settings.client_documents_container_name)
    return LocalContentStorage(settings, root=settings.client_documents_dir)


def get_merchandise_image_storage(settings: Settings) -> ObjectStorage:
    """Merchandise product photographs and size guides (v2.20.0): their own
    private container/directory, streamed only by the merchandise image
    endpoint (eligible customers for published products; catalogue
    Management for everything)."""
    if settings.content_storage_backend == "azure":
        return _cached_azure_storage(
            settings.azure_storage_account_name, settings.merchandise_images_container_name
        )
    return LocalContentStorage(settings, root=settings.merchandise_images_dir)


def get_merchandise_artwork_storage(settings: Settings) -> ObjectStorage:
    """Customer-supplied branding artwork (v2.20.0): confidential to the
    uploading client and Dijital staff, so deliberately NOT the catalogue
    image store - no catalogue endpoint can ever read it."""
    if settings.content_storage_backend == "azure":
        return _cached_azure_storage(
            settings.azure_storage_account_name, settings.merchandise_artwork_container_name
        )
    return LocalContentStorage(settings, root=settings.merchandise_artwork_dir)


def save_upload(body: bytes, *, settings: Settings) -> str:
    """
    Validates and stores one image, returning its served URL
    (MEDIA_URL_PREFIX + generated filename). Raises ContentStorageError
    for anything that fails validation - callers turn that into an HTTP
    400, never a 500.
    """
    if len(body) > settings.announcement_media_max_bytes:
        raise ContentStorageError(
            f"Image exceeds the {settings.announcement_media_max_bytes // (1024 * 1024)}MB size limit"
        )

    content_type = sniff_image_content_type(body)
    if content_type is None or content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise ContentStorageError("Unrecognized image format - only JPEG, PNG, GIF and WEBP are accepted")

    filename = f"{uuid.uuid4().hex}{extension_for_content_type(content_type)}"
    get_storage(settings).write(filename, body)
    return f"{MEDIA_URL_PREFIX}{filename}"


def save_raw(body: bytes, *, extension: str, settings: Settings) -> str:
    """
    Stores already-validated bytes under a server-generated filename,
    same storage/URL scheme as save_upload - used for the PDF attachment
    path, where the caller (app/api/v1/admin.py) has already validated
    format and size via app/services/document_sniff.py before calling
    this. Kept separate from save_upload so image-specific validation
    stays image-specific, not accidentally reused for a different format.
    """
    filename = f"{uuid.uuid4().hex}{extension}"
    get_storage(settings).write(filename, body)
    return f"{MEDIA_URL_PREFIX}{filename}"


def is_stored_media_url(url: str) -> bool:
    """True only for a URL this store itself issued - never true for an
    externally-hosted https:// image URL, which delete_stored_media must
    never touch."""
    return bool(url) and url.startswith(MEDIA_URL_PREFIX)


def resolve_stored_media_path(filename: str, *, settings: Settings) -> Path | None:
    """
    Local-filesystem-only helper: resolves a requested filename to a real
    path strictly inside the configured media directory, or None if it
    doesn't exist or the name would escape that directory. Only meaningful
    for the "local" backend (kept for direct filesystem inspection/tests);
    callers wanting a backend-agnostic read should use read_stored_media.
    """
    if not _valid_object_name(filename):
        return None
    root = Path(settings.announcement_media_dir)
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    candidate = (root / filename).resolve()
    if candidate.parent != root:
        return None
    if not candidate.is_file():
        return None
    return candidate


def read_stored_media(filename: str, *, settings: Settings) -> bytes | None:
    """
    Backend-agnostic read: returns the stored object's bytes for either
    the local or Azure Blob backend, or None if it doesn't exist / the
    name fails the path-traversal guard. This is what the authenticated
    proxy endpoint (app/api/v1/dashboard.py) calls - it never serves a
    raw blob URL to the client.
    """
    if not _valid_object_name(filename):
        return None
    return get_storage(settings).read(filename)


def delete_stored_media(url: str, *, settings: Settings) -> None:
    """
    Deletes the object behind a previously-issued stored-media URL, if it
    is still safely resolvable. A no-op (not an error) for a URL this
    store didn't issue, a URL that doesn't resolve to an existing object,
    or an attempted path-traversal filename - deletion is best-effort
    cleanup, never a reason to fail the surrounding announcement
    update/delete request.
    """
    if not is_stored_media_url(url):
        return
    filename = url[len(MEDIA_URL_PREFIX) :]
    if not _valid_object_name(filename):
        return
    get_storage(settings).delete(filename)
