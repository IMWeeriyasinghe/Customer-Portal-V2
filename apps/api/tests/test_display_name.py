import pytest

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


# --- Preferred Name tier (the FINAL rule, docs/integrations/bamboohr/BAMBOO_MAPPING.md) ---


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


# --- single-part Preferred Name that equals the legal Last Name -------------
# BambooHR sometimes carries the surname itself in preferredName. That is not
# a nickname: "Afra"/"Afra" must render "Mohamed Afra" (normal legal order),
# never "Afra Afra" and never the reversed "Afra Mohamed".


@pytest.mark.parametrize(
    ("first", "last", "preferred", "expected"),
    [
        ("Mohamed", "Afra", "Afra", "Mohamed Afra"),
        ("Mohamed", "Abdullah", "Abdullah", "Mohamed Abdullah"),
        ("Shahid", "Aziz", "Aziz", "Shahid Aziz"),
        ("Madushanka", "Weeriyasinghe", "Maddie", "Maddie Weeriyasinghe"),
        (
            "Madushanka",
            "Weeriyasinghe",
            "Maddie Weeriyasinghe",
            "Maddie Weeriyasinghe",
        ),
        ("Mary", "Watson", "Mary Jane Watson", "Mary Jane Watson"),
        ("Madushanka", "Weeriyasinghe", "", "Madushanka Weeriyasinghe"),
        ("Mohamed", "Afra", "AFRA", "Mohamed Afra"),
        ("Mohamed", "Afra", "afra", "Mohamed Afra"),
    ],
)
def test_mandatory_matrix(first, last, preferred, expected):
    assert resolve_display_name(preferred, "", first, last) == expected


def test_single_part_preferred_equal_to_last_name_uses_legal_first_last():
    assert resolve_display_name("Afra", "", "Mohamed", "Afra") == "Mohamed Afra"


def test_surname_equal_preferred_is_case_insensitive_both_directions():
    assert resolve_display_name("AFRA", "", "Mohamed", "afra") == "Mohamed afra"
    assert resolve_display_name("  aZiz ", "", "Shahid", "Aziz") == "Shahid Aziz"


def test_surname_equal_preferred_with_repeated_internal_whitespace_in_legal():
    # legal names carry accidental double spacing; result is still collapsed
    assert resolve_display_name("Afra", "", "Mohamed  ", "  Afra") == "Mohamed Afra"


def test_surname_equal_preferred_but_no_legal_first_name_falls_through_to_last():
    # equality branch computes "{first} {last}".strip() -> just the surname,
    # which is non-blank, so it is returned (never "Afra Afra").
    assert resolve_display_name("Afra", "", "", "Afra") == "Afra"
    assert resolve_display_name("Afra", "", "", "Afra") != "Afra Afra"


def test_single_part_preferred_DIFFERENT_from_last_still_pairs_with_last():
    # regression guard: the new equality carve-out must not swallow the
    # ordinary nickname case.
    assert resolve_display_name("Maddie", "", "Madushanka", "Weeriyasinghe") == "Maddie Weeriyasinghe"
    assert resolve_display_name("Sam", "", "Samantha", "Jones") == "Sam Jones"


def test_multi_part_preferred_containing_the_surname_is_not_reordered_or_duplicated():
    r = resolve_display_name("Mary Jane Watson", "", "Mary", "Watson")
    assert r == "Mary Jane Watson"
    assert r.split().count("Watson") == 1


def test_duplicate_surname_bug_cases_are_fixed():
    for first, last in [("Mohamed", "Afra"), ("Mohamed", "Abdullah"), ("Shahid", "Aziz")]:
        r = resolve_display_name(last, "", first, last)
        assert r == f"{first} {last}"
        assert r != f"{last} {last}"
