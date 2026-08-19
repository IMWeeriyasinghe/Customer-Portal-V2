from app.integrations.bamboo.upsert_rules import (
    BENCH_CLIENT_NAME_NORMALIZED,
    BENCH_DEFAULT_CLIENT_NAME,
    DIJITAL_TEAM_CLIENT_NAME,
    DIJITAL_TEAM_CLIENT_NAME_NORMALIZED,
    remove_empty_values,
    resolve_client_name,
)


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
    assert (name, method) == ("Internal Bench", "bench_department_default")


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


# --- UAT Round 3: Dijital Team / Internal Bench must never conflate --------


def test_genuine_explicit_dijital_team_assignment_resolves_as_its_own_real_client():
    """
    A real, explicit "Dijital Team" Client Details entry resolves through
    the same explicit-field priority as any other real client name - it
    must never be routed through (or collide with) the bench-department
    fallback path.
    """
    name, method = resolve_client_name(
        explicit_client_field="Dijital Team",
        department="",
        known_client_names_normalized=set(),
    )
    assert (name, method) == ("Dijital Team", "explicit_client_field")


def test_bench_default_and_dijital_team_names_are_distinct_and_never_collide():
    """
    The exact conflation bug this fix resolves: the bench-fallback default
    and a genuine Dijital Team assignment must never normalize to the same
    key, or they would land on the same Client row again.
    """
    assert BENCH_DEFAULT_CLIENT_NAME != DIJITAL_TEAM_CLIENT_NAME
    assert BENCH_CLIENT_NAME_NORMALIZED != DIJITAL_TEAM_CLIENT_NAME_NORMALIZED
