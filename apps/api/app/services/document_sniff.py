"""
PDF-only document validation (UAT remediation round 2, item 4). DOCX is
explicitly deferred - a bare ZIP signature can't prove a file is a real
DOCX (any ZIP passes it), and secure DOCX validation (verifying
[Content_Types].xml/word/document.xml entries, enforcing per-entry and
total size limits, guarding against zip-slip and zip-bomb ratios,
rejecting macro-bearing content) is real work not implemented here rather
than shipped half-safe.
"""

PDF_CONTENT_TYPE = "application/pdf"
_PDF_HEADER = b"%PDF-"
_PDF_EOF_MARKER = b"%%EOF"
# Real PDFs can have trailing bytes after the last %%EOF (incremental
# updates, cross-reference streams) - only look in a reasonable tail
# window, not requiring it to be the literal last bytes.
_EOF_SEARCH_WINDOW = 2048


def sniff_pdf(body: bytes) -> bool:
    """True only for bytes that look like a real, complete PDF: the
    magic-byte header AND a %%EOF marker somewhere near the end (a
    truncated/corrupt upload with a valid header but no trailer is
    rejected, not just any file starting with %PDF-)."""
    if not body.startswith(_PDF_HEADER):
        return False
    tail = body[-_EOF_SEARCH_WINDOW:] if len(body) > _EOF_SEARCH_WINDOW else body
    return _PDF_EOF_MARKER in tail
