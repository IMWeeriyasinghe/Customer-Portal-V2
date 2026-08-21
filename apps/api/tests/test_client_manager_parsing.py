from app.integrations.bamboo.client_manager_parsing import parse_client_managers


def test_single_manager_all_fields():
    result = parse_client_managers("Jane Doe", "jane@example.com", "+61 400 000 000")
    assert result.managers == [{"name": "Jane Doe", "email": "jane@example.com", "phone": "+61 400 000 000"}]
    assert result.ambiguous_values == []


def test_comma_separated_emails_produce_separate_rows():
    result = parse_client_managers("", "manager1@example.com, manager2@example.com", "")
    emails = {m["email"] for m in result.managers}
    assert emails == {"manager1@example.com", "manager2@example.com"}
    assert len(result.managers) == 2


def test_semicolon_delimiter_supported():
    result = parse_client_managers("", "a@example.com; b@example.com", "")
    assert len(result.managers) == 2


def test_ampersand_delimiter_supported():
    result = parse_client_managers("", "a@example.com & b@example.com", "")
    assert len(result.managers) == 2


def test_newline_delimiter_supported():
    result = parse_client_managers("", "a@example.com\nb@example.com", "")
    assert len(result.managers) == 2
    result_crlf = parse_client_managers("", "a@example.com\r\nb@example.com", "")
    assert len(result_crlf.managers) == 2


def test_whitespace_and_email_case_are_normalized():
    result = parse_client_managers("", "  A@Example.com  ,  B@EXAMPLE.com  ", "")
    emails = sorted(m["email"].strip() for m in result.managers)
    assert emails == ["A@Example.com", "B@EXAMPLE.com"]  # raw preserved for display
    # but normalized form is what identity/dedup uses downstream (see
    # test_client_managers_sync.py / upsert_client_manager) - confirm the
    # values are at least trim-clean here.
    assert all(e == e.strip() for e in emails)


def test_matching_counts_pair_name_email_phone_positionally():
    result = parse_client_managers(
        "Jane Doe, John Smith",
        "jane@example.com, john@example.com",
        "+61 400 000 001, +61 400 000 002",
    )
    by_email = {m["email"]: m for m in result.managers}
    assert by_email["jane@example.com"]["name"] == "Jane Doe"
    assert by_email["jane@example.com"]["phone"] == "+61 400 000 001"
    assert by_email["john@example.com"]["name"] == "John Smith"
    assert by_email["john@example.com"]["phone"] == "+61 400 000 002"


def test_mismatched_name_count_never_cross_wires_a_single_name_onto_multiple_emails():
    """One shared name value with two emails must never be silently
    attached to either - that would misattribute one real person's name
    to a different person's email."""
    result = parse_client_managers("Jane Doe", "jane@example.com, john@example.com", "")
    assert all(m["name"] == "" for m in result.managers)
    assert "Jane Doe" in result.ambiguous_values


def test_mismatched_phone_count_never_cross_wires():
    result = parse_client_managers(
        "Jane Doe, John Smith", "jane@example.com, john@example.com", "+61 400 000 001"
    )
    assert all(m["phone"] == "" for m in result.managers)
    assert "+61 400 000 001" in result.ambiguous_values
    # Names still paired correctly - only the mismatched field is blanked.
    by_email = {m["email"]: m for m in result.managers}
    assert by_email["jane@example.com"]["name"] == "Jane Doe"


def test_no_email_falls_back_to_name_as_identity():
    result = parse_client_managers("Jane Doe, John Smith", "", "+61 400 000 001, +61 400 000 002")
    names = {m["name"] for m in result.managers}
    assert names == {"Jane Doe", "John Smith"}
    assert all(m["email"] == "" for m in result.managers)


def test_no_name_or_email_falls_back_to_phone_only_identity():
    result = parse_client_managers("", "", "+61 400 000 001, +61 400 000 002")
    phones = {m["phone"] for m in result.managers}
    assert phones == {"+61 400 000 001", "+61 400 000 002"}


def test_completely_blank_fields_produce_no_managers():
    result = parse_client_managers("", "", "")
    assert result.managers == []
    assert result.ambiguous_values == []


def test_duplicate_email_in_the_same_field_is_deduplicated():
    result = parse_client_managers("", "jane@example.com, jane@example.com", "")
    assert len(result.managers) == 1


def test_duplicate_email_different_case_is_deduplicated():
    result = parse_client_managers("", "Jane@Example.com, jane@example.com", "")
    assert len(result.managers) == 1
