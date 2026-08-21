from app.services.display_name import resolve_display_name


def test_prefers_display_name_when_present():
    assert resolve_display_name("Nadia Silva", "Nadia", "Silva", "nadia@example.com") == "Nadia Silva"


def test_falls_back_to_trimmed_first_last_when_display_name_blank():
    assert resolve_display_name("", "Nadia", "Silva", "nadia@example.com") == "Nadia Silva"
    assert resolve_display_name(None, "  Nadia  ", "  Silva  ", None) == "Nadia Silva"


def test_falls_back_to_email_when_no_name_at_all():
    assert resolve_display_name("", "", "", "nadia@example.com") == "nadia@example.com"
    assert resolve_display_name(None, None, None, "nadia@example.com") == "nadia@example.com"


def test_falls_back_to_unnamed_employee_as_final_default():
    assert resolve_display_name("", "", "", "") == "Unnamed employee"
    assert resolve_display_name(None, None, None, None) == "Unnamed employee"


def test_never_produces_none_none_or_a_bare_space():
    result = resolve_display_name(None, None, None, None)
    assert "None" not in result
    assert result.strip() == result
    assert result != ""


def test_first_name_only_still_resolves():
    assert resolve_display_name("", "Nadia", "", None) == "Nadia"
    assert resolve_display_name(None, "Nadia", None, None) == "Nadia"


def test_last_name_only_still_resolves():
    assert resolve_display_name("", "", "Silva", None) == "Silva"


def test_allow_unnamed_fallback_false_returns_blank_instead_of_placeholder():
    """The persistence/sync layer (app/integrations/bamboo/source.py) uses
    this - a genuinely unresolved employee is stored blank, never the
    literal 'Unnamed employee' string, so it stays distinguishable from a
    resolved name for a future backfill/enrichment pass."""
    assert resolve_display_name("", "", "", "", allow_unnamed_fallback=False) == ""
    assert resolve_display_name(None, None, None, None, allow_unnamed_fallback=False) == ""


def test_allow_unnamed_fallback_false_still_resolves_normally_when_data_exists():
    assert resolve_display_name("", "Nadia", "Silva", None, allow_unnamed_fallback=False) == "Nadia Silva"
    result = resolve_display_name("", "", "", "nadia@example.com", allow_unnamed_fallback=False)
    assert result == "nadia@example.com"
