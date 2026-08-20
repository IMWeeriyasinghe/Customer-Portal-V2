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
