"""
Server-side HTML sanitization for the product's only rich-text fields:
``PortalAnnouncement.title`` / ``.subtitle`` (Dashboard content management).

Portal Admins may apply light inline formatting - bold / italic / underline /
strikethrough, links, and bullet / numbered lists - plus any emoji. Everything
else (``<script>``/``<style>``/``<iframe>``, ``on*`` event-handler attributes,
``javascript:`` / ``data:`` URLs, ``class``/``style``/``id`` attributes, forms,
images) is stripped here, on write, so the value persisted to the database is
already safe for the Dashboard to render with ``dangerouslySetInnerHTML``.

This module is the single source of truth for the allowlist. The frontend
rich-text editor is only a convenience; whatever HTML it produces is
re-sanitized here on every create/update, so a hand-crafted API request can't
smuggle anything past it.
"""

import nh3

# Inline + simple block formatting only - no headings, tables, media, spans
# with styling, etc. `span` is allowed with no attributes so the browser's
# execCommand output (which sometimes wraps text in a bare <span>) round-trips
# cleanly instead of losing the text.
_ALLOWED_TAGS: set[str] = {
    "b",
    "strong",
    "i",
    "em",
    "u",
    "s",
    "strike",
    "a",
    "br",
    "p",
    "ul",
    "ol",
    "li",
    "span",
}

# Only <a> keeps any attributes, and only href/title. nh3 additionally
# rewrites/removes the href if its scheme isn't in `_ALLOWED_URL_SCHEMES`.
_ALLOWED_ATTRIBUTES: dict[str, set[str]] = {"a": {"href", "title"}}

_ALLOWED_URL_SCHEMES: set[str] = {"http", "https", "mailto"}

# Forced onto every surviving <a> - defeats tab-nabbing and tells crawlers
# not to follow admin-entered links.
_LINK_REL = "noopener noreferrer nofollow"


def sanitize_rich_text(value: str | None) -> str:
    """Return `value` with only the allowlisted formatting kept; '' for falsy input."""
    if not value:
        return ""
    return nh3.clean(
        value,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRIBUTES,
        url_schemes=_ALLOWED_URL_SCHEMES,
        link_rel=_LINK_REL,
        strip_comments=True,
    ).strip()


def rich_text_to_plain(value: str | None) -> str:
    """Tag-stripped plain text - for audit-log details, notifications, dialogs."""
    if not value:
        return ""
    return nh3.clean(value, tags=set(), attributes={}).strip()
