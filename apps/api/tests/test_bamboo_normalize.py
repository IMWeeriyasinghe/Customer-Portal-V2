from app.integrations.bamboo.normalize import bamboo_get_value, normalize_text, parse_bool, to_number_or_zero


def test_bamboo_get_value_exact_match():
    assert bamboo_get_value({"4561": "Acme"}, "4561") == "Acme"


def test_bamboo_get_value_case_insensitive_match():
    assert bamboo_get_value({"Client Name": "Acme"}, "client name") == "Acme"


def test_bamboo_get_value_normalized_match():
    assert bamboo_get_value({"Client  Name!!": "Acme"}, "clientname") == "Acme"


def test_bamboo_get_value_missing_returns_empty_string():
    assert bamboo_get_value({"other": "x"}, "4561", "Client Name") == ""


def test_normalize_text():
    assert normalize_text(" Internal Bench! ") == "internalbench"


def test_parse_bool():
    assert parse_bool("Yes") is True
    assert parse_bool("0") is False
    assert parse_bool("maybe") is None


def test_to_number_or_zero():
    assert to_number_or_zero("1,234.5") == 1234.5
    assert to_number_or_zero("") == 0.0
    assert to_number_or_zero("not-a-number") == 0.0
