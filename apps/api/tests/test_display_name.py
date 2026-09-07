from app.services.display_name import resolve_display_name

# --- existing lower tiers (unchanged behaviour, updated for the new leading arg) ---


def test_prefers_existing_display_name_over_first_last_when_no_preferred():
    assert resolve_display_name("", "Nadia Silva", "Nadia", "Silva", "nadia@example.com") == "Nadia Silva"


def test_falls_back_to_trimmed_first_last_when_display_name_blank():
    assert resolve_display_name("", "", "Nadia", "Silva", "nadia@example.com") == "Nadia Silva"
    assert resolve_display_name(None, None, "  Nadia  ", "  Silva  ", None) == "Nadia Silva"


def test_falls_back_to_email_when_no_name_at_all():
    assert resolve_display_name("", "", "", "", "nadia@example.com") == "nadia@example.com"
    assert resolve_display_name(None, None, None, None, "nadia@example.com") == "nadia@example.com"


def test_falls_back_to_unnamed_employee_as_final_default():
    assert resolve_display_name("", "", "", "", "") == "Unnamed employee"
    assert resolve_display_name(None, None, None, None, None) == "Unnamed employee"


def test_never_produces_none_none_or_a_bare_space():
    result = resolve_display_name(None, None, None, None, None)
    assert "None" not in result
    assert result.strip() == result
    assert result != ""


def test_first_name_only_still_resolves():
    assert resolve_display_name("", "", "Nadia", "", None) == "Nadia"
    assert resolve_display_name(None, None, "Nadia", None, None) == "Nadia"


def test_last_name_only_still_resolves():
    assert resolve_display_name("", "", "", "Silva", None) == "Silva"


def test_allow_unnamed_fallback_false_returns_blank_instead_of_placeholder():
    """The persistence/sync layer (app/integrations/bamboo/source.py) uses
    this - a genuinely unresolved employee is stored blank, never the
    literal 'Unnamed employee' string, so it stays distinguishable from a
    resolved name for a future backfill/enrichment pass."""
    assert resolve_display_name("", "", "", "", "", allow_unnamed_fallback=False) == ""
    assert resolve_display_name(None, None, None, None, None, allow_unnamed_fallback=False) == ""


def test_allow_unnamed_fallback_false_still_resolves_normally_when_data_exists():
    assert resolve_display_name("", "", "Nadia", "Silva", None, allow_unnamed_fallback=False) == "Nadia Silva"
    result = resolve_display_name("", "", "", "", "nadia@example.com", allow_unnamed_fallback=False)
    assert result == "nadia@example.com"


# --- Preferred Name tier (the FINAL rule, docs/BAMBOO_MAPPING.md) ---


def test_two_part_preferred_name_used_verbatim_surname_not_duplicated():
    result = resolve_display_name(
        "Maddie Weeriyasinghe", "Madushanka Weeriyasinghe", "Madushanka", "Weeriyasinghe"
    )
    assert result == "Maddie Weeriyasinghe"
    # explicit: the legal surname appears exactly once
    assert result.split().count("Weeriyasinghe") == 1


def test_more_than_two_part_preferred_name_used_verbatim():
    assert resolve_display_name("Mary Jane Watson", "", "Mary", "Watson") == "Mary Jane Watson"


def test_single_part_preferred_name_paired_with_legal_last_name():
    assert resolve_display_name("Maddie", "", "Madushanka", "Weeriyasinghe") == "Maddie Weeriyasinghe"


def test_single_part_preferred_name_without_last_name_falls_through_to_legal_first():
    # A bare single token with no surname is not trusted as a complete
    # display name - falls through to the legal names.
    assert resolve_display_name("Maddie", "Madushanka X", "Madushanka", "") == "Madushanka"


def test_blank_preferred_name_falls_through_to_legal_first_last():
    assert resolve_display_name("", "", "Madushanka", "Weeriyasinghe") == "Madushanka Weeriyasinghe"


def test_whitespace_only_preferred_name_is_ignored():
    assert resolve_display_name("   ", "", "Madushanka", "Weeriyasinghe") == "Madushanka Weeriyasinghe"
    assert resolve_display_name("\t\n ", "", "Madushanka", "Weeriyasinghe") == "Madushanka Weeriyasinghe"


def test_repeated_internal_whitespace_collapsed_in_two_part_preferred():
    assert (
        resolve_display_name("Maddie   Weeriyasinghe", "", "Madushanka", "Weeriyasinghe")
        == "Maddie Weeriyasinghe"
    )


def test_padded_single_part_preferred_name_is_trimmed_then_paired():
    assert resolve_display_name("  Maddie  ", "", "Madushanka", "Weeriyasinghe") == "Maddie Weeriyasinghe"


def test_missing_first_name_with_no_preferred():
    assert resolve_display_name("", "", "", "Weeriyasinghe") == "Weeriyasinghe"


def test_missing_last_name_with_no_preferred():
    assert resolve_display_name("", "", "Madushanka", "") == "Madushanka"


def test_existing_display_name_normalized_when_only_fallback_left():
    assert resolve_display_name("", "  Legacy   Name ", "", "") == "Legacy Name"


def test_email_fallback_when_everything_else_blank():
    assert resolve_display_name("", "", "", "", "a@b.com") == "a@b.com"


def test_unnamed_fallback_ui_but_blank_for_sync():
    assert resolve_display_name("", "", "", "", "") == "Unnamed employee"
    assert resolve_display_name("", "", "", "", "", allow_unnamed_fallback=False) == ""


def test_preferred_name_beats_a_populated_existing_display_name():
    # display_name is legal "First Last" today; the preferred name must win.
    assert (
        resolve_display_name("Maddie", "Madushanka Weeriyasinghe", "Madushanka", "Weeriyasinghe")
        == "Maddie Weeriyasinghe"
    )
