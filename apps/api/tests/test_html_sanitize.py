"""
Unit tests for the announcement rich-text sanitizer
(app/services/html_sanitize.py). The allowlist here is security-relevant:
its output is rendered by the Dashboard with dangerouslySetInnerHTML.
"""

from app.services.html_sanitize import rich_text_to_plain, sanitize_rich_text


def test_keeps_allowlisted_inline_formatting():
    html = "<b>bold</b> <i>i</i> <em>e</em> <u>u</u> <s>s</s> <strong>x</strong>"
    assert sanitize_rich_text(html) == html


def test_keeps_lists_and_paragraphs():
    html = "<p>intro</p><ul><li>one</li><li>two</li></ul><ol><li>a</li></ol>"
    assert sanitize_rich_text(html) == html


def test_preserves_emoji_and_unicode():
    assert sanitize_rich_text("Launch \U0001f680 — café") == "Launch \U0001f680 — café"


def test_strips_script_and_style():
    assert "alert" not in sanitize_rich_text("<script>alert(1)</script>hi")
    assert sanitize_rich_text("<style>*{}</style>hi") == "hi"


def test_strips_event_handlers_and_js_urls():
    out = sanitize_rich_text('<a href="javascript:alert(1)" onclick="steal()">x</a>')
    assert "onclick" not in out
    assert "javascript:" not in out
    assert ">x</a>" in out  # text content survives, dangerous attrs don't


def test_keeps_safe_links_and_forces_rel():
    out = sanitize_rich_text('<a href="https://example.com">go</a>')
    assert 'href="https://example.com"' in out
    assert "noopener" in out and "nofollow" in out


def test_strips_disallowed_tags_but_keeps_text():
    out = sanitize_rich_text('<div class="x" style="color:red"><h1>Big</h1> body <img src=x></div>')
    assert "<div" not in out and "<h1" not in out and "<img" not in out
    assert "Big" in out and "body" in out


def test_empty_and_none():
    assert sanitize_rich_text("") == ""
    assert sanitize_rich_text(None) == ""
    assert rich_text_to_plain(None) == ""


def test_markup_only_title_collapses_to_empty():
    # The create endpoint relies on this to reject a title with no real text.
    assert rich_text_to_plain(sanitize_rich_text("<b><i></i></b>")) == ""


def test_rich_text_to_plain_strips_all_tags():
    assert rich_text_to_plain("<b>Bold</b> and <a href='https://x'>link</a>") == "Bold and link"
