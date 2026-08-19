"""
Local-development image storage for the Admin Content Management feature
(Gate 5 UAT remediation). A deliberately small, swappable abstraction:
`save_upload`/`delete_stored_media`/`is_stored_media_url` are the only
surface a caller needs, so a future Azure Blob Storage implementation can
replace this module's internals without touching app/api/v1/admin.py.

Design constraints (from the approved plan):
- never store raw image bytes/base64 in SQL - only a served URL string
  on the PortalAnnouncement row;
- validate the actual bytes (magic-number sniffing, never a client-
  supplied Content-Type or filename) and enforce a size cap;
- generate the on-disk filename ourselves - a client-supplied filename is
  never trusted or reused;
- deletion is guarded against path traversal and against ever touching a
  file outside the configured media directory, and never attempts to
  "delete" an externally-hosted https:// URL.
"""
import uuid
from pathlib import Path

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
# static mount).
MEDIA_URL_PREFIX = "/api/v1/dashboard/media/"


class ContentStorageError(ValueError):
    """Raised for any rejected upload (bad format, too large) or invalid delete target."""


def _media_root(settings: Settings) -> Path:
    root = Path(settings.announcement_media_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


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
    root = _media_root(settings)
    (root / filename).write_bytes(body)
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
    root = _media_root(settings)
    (root / filename).write_bytes(body)
    return f"{MEDIA_URL_PREFIX}{filename}"


def is_stored_media_url(url: str) -> bool:
    """True only for a URL this store itself issued - never true for an
    externally-hosted https:// image URL, which delete_stored_media must
    never touch."""
    return bool(url) and url.startswith(MEDIA_URL_PREFIX)


def resolve_stored_media_path(filename: str, *, settings: Settings) -> Path | None:
    """
    Resolves a requested filename to a real path strictly inside the
    configured media directory, or None if it doesn't exist or the name
    would escape that directory (path traversal guard: reject any
    separator/parent-reference before touching the filesystem, then
    re-confirm via the resolved path's parent after resolution).
    """
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    root = _media_root(settings).resolve()
    candidate = (root / filename).resolve()
    if candidate.parent != root:
        return None
    if not candidate.is_file():
        return None
    return candidate


def delete_stored_media(url: str, *, settings: Settings) -> None:
    """
    Deletes the file behind a previously-issued stored-media URL, if it
    is still safely inside the configured media directory. A no-op (not
    an error) for a URL this store didn't issue, a URL that doesn't
    resolve to an existing file, or an attempted path-traversal filename
    - deletion is best-effort cleanup, never a reason to fail the
    surrounding announcement update/delete request.
    """
    if not is_stored_media_url(url):
        return
    filename = url[len(MEDIA_URL_PREFIX) :]
    path = resolve_stored_media_path(filename, settings=settings)
    if path is not None:
        path.unlink(missing_ok=True)
