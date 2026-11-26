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


# Merchandise catalogue images (v2.20.0): JPEG, PNG and WebP only (no GIF).
MERCHANDISE_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}


def image_dimensions(body: bytes) -> tuple[int, int] | None:
    """(width, height) read from the image header, or None when the header
    is malformed/truncated. Pure parsing - no image library, nothing is
    decoded or executed. Supports JPEG (SOFn marker), PNG (IHDR) and WebP
    (VP8 / VP8L / VP8X)."""
    try:
        if body.startswith(b"\x89PNG\r\n\x1a\n"):
            if body[12:16] != b"IHDR":
                return None
            return int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big")
        if body.startswith(b"RIFF") and body[8:12] == b"WEBP":
            chunk = body[12:16]
            if chunk == b"VP8X":
                return 1 + int.from_bytes(body[24:27], "little"), 1 + int.from_bytes(body[27:30], "little")
            if chunk == b"VP8L":
                if body[20] != 0x2F:
                    return None
                bits = int.from_bytes(body[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if chunk == b"VP8 ":
                if body[23:26] != b"\x9d\x01\x2a":
                    return None
                return (
                    int.from_bytes(body[26:28], "little") & 0x3FFF,
                    int.from_bytes(body[28:30], "little") & 0x3FFF,
                )
            return None
        if body.startswith(b"\xff\xd8"):
            i = 2
            while i + 9 < len(body):
                if body[i] != 0xFF:
                    return None
                marker = body[i + 1]
                if marker == 0xFF:  # fill byte
                    i += 1
                    continue
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                length = int.from_bytes(body[i + 2 : i + 4], "big")
                if length < 2:
                    return None
                # SOF0..SOF15 except DHT (C4), JPG (C8) and DAC (CC).
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    return int.from_bytes(body[i + 7 : i + 9], "big"), int.from_bytes(body[i + 5 : i + 7], "big")
                i += 2 + length
            return None
    except IndexError:
        return None
    return None
