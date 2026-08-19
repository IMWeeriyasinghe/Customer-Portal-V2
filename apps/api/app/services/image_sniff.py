"""
Shared image-format detection by magic bytes, not by a caller-supplied or
upstream-reported Content-Type header (which can lie - BambooHR's own
photo CDN serves real photos as generic application/octet-stream). Used
by both the BambooHR photo proxy (app/api/v1/staff.py) and the local
announcement-media upload store (app/services/content_storage.py) so the
two never drift out of sync on what counts as a real, safe image.
"""

ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}

_EXTENSION_BY_CONTENT_TYPE = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
}


def sniff_image_content_type(body: bytes) -> str | None:
    """Returns a recognized image/* content type, or None if the bytes
    don't match any supported format's magic number."""
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        return "image/webp"
    return None


def extension_for_content_type(content_type: str) -> str:
    return _EXTENSION_BY_CONTENT_TYPE.get(content_type, "")
