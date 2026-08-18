from app.integrations.bamboo.upsert_rules import remove_empty_values, resolve_client_name


def test_explicit_field_wins():
    name, method = resolve_client_name(
        explicit_client_field="Acme Corp",
        department="Internal Bench",
        known_client_names_normalized={"acmecorp"},
    )
    assert (name, method) == ("Acme Corp", "explicit_client_field")


def test_bench_department_uses_bench_default():
    name, method = resolve_client_name(
        explicit_client_field="",
        department="Internal Bench",
        known_client_names_normalized=set(),
    )
    assert (name, method) == ("Dijital Team", "bench_department_default")


def test_department_exact_match_when_no_explicit_field():
    name, method = resolve_client_name(
        explicit_client_field="",
        department="Frozen IT",
        known_client_names_normalized={"frozenit"},
    )
    assert (name, method) == ("Frozen IT", "department_exact_match")


def test_blank_client_never_silently_defaults_without_opt_in():
    """Regression test for the legacy 'every blank client resolves to Dijital Team' bug."""
    name, method = resolve_client_name(
        explicit_client_field="",
        department="Some Unmatched Department",
        known_client_names_normalized={"acmecorp"},
    )
    assert name == ""
    assert method == "not_resolved"


def test_default_fallback_only_when_explicitly_enabled():
    name, method = resolve_client_name(
        explicit_client_field="",
        department="Unmatched",
        known_client_names_normalized=set(),
        allow_default_fallback=True,
        default_client_name="Dijital Team",
    )
    assert (name, method) == ("Dijital Team", "default_client_fallback")


def test_remove_empty_values_drops_none_and_blank_strings():
    payload = {"a": "value", "b": "", "c": None, "d": "   ", "e": 0, "f": False}
    assert remove_empty_values(payload) == {"a": "value", "e": 0, "f": False}
