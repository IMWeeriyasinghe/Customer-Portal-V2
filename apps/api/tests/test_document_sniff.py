from app.services.document_sniff import sniff_pdf


def test_sniff_pdf_accepts_a_real_pdf_with_header_and_trailer():
    body = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    assert sniff_pdf(body) is True


def test_sniff_pdf_rejects_a_header_only_truncated_file():
    body = b"%PDF-1.4\nsome content but no trailer at all" + b"x" * 3000
    assert sniff_pdf(body) is False


def test_sniff_pdf_rejects_non_pdf_bytes():
    assert sniff_pdf(b"just some text") is False
    assert sniff_pdf(b"PK\x03\x04" + b"\x00" * 32) is False  # a ZIP, not a PDF
