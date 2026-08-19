"""
Data-integrity rules ported from the legacy sync service (FLOW.md §7),
re-implemented as pure, independently tested functions rather than copied
code. These fixed two real production bugs in the legacy system:

1. A blank/missing client value from BambooHR must never silently default
   to a misleading client (the legacy "every blank client resolves to
   Dijital Team" bug) — see resolve_client_name().
2. An empty value from the source must never overwrite a previously
   synced, valid value in the destination — see remove_empty_values().
"""
from typing import Any

BENCH_DEPARTMENT_NAMES = {"internal bench", "bench"}

# The single canonical Internal Bench pseudo-client name/key. Shared (not
# duplicated) between the sync glue (app/integrations/bamboo/source.py)
# and app/repositories/clients.py, which uses BENCH_CLIENT_NAME_NORMALIZED
# to automatically flag any client row under this name as
# Client.is_internal_bench — regardless of whether it was created via the
# bench-department fallback or via an employee's own explicit (but
# bench-named) Client Details entry, both represent the same real-world
# pseudo-client and must carry the same authorization-boundary flag.
#
# IMPORTANT (UAT Round 3 classification fix): this used to be "Dijital
# Team", which meant the bench-fallback pseudo-client and a genuine
# explicit Dijital Team client assignment resolved to the exact same
# client row - the conflation bug the business owner reported. The
# bench-fallback default is now its own distinct name so a genuine
# Dijital Team assignment (via the explicit Client field, priority 1
# below) and a bench-department fallback (priority 3) can never collide
# on the same client row again. The historical row still named "Dijital
# Team" that was flagged is_internal_bench=True before this fix is
# migrated to classification="needs_review" (see the accompanying Alembic
# migration) - it is never renamed or reused, only retired.
BENCH_DEFAULT_CLIENT_NAME = "Internal Bench"

# A genuine, explicit Dijital Team assignment resolves through the same
# "explicit Client field" priority-1 path as any other real client name -
# this constant exists only so app/repositories/clients.py can recognize
# the resulting client row and set Client.classification="dijital_team"
# (never is_internal_bench=True) for it, with the same evidentiary
# standard as any external client - never inferred from "not bench".
DIJITAL_TEAM_CLIENT_NAME = "Dijital Team"


def normalize_key(value: str) -> str:
    return "".join(ch for ch in (value or "").strip().lower() if ch.isalnum())


BENCH_CLIENT_NAME_NORMALIZED = normalize_key(BENCH_DEFAULT_CLIENT_NAME)
DIJITAL_TEAM_CLIENT_NAME_NORMALIZED = normalize_key(DIJITAL_TEAM_CLIENT_NAME)


def resolve_client_name(
    *,
    explicit_client_field: str,
    department: str,
    known_client_names_normalized: set[str],
    bench_default_client_name: str = BENCH_DEFAULT_CLIENT_NAME,
    allow_default_fallback: bool = False,
    default_client_name: str = "",
) -> tuple[str, str]:
    """
    Safe client-name resolution priority (ported from the legacy
    "check_multiple_employee_client_department_sources" fix):

      1. The explicit Bamboo Client field, if populated.
      2. Department, ONLY when it exactly matches a known client name.
      3. A Bench department -> the configured bench default client.
      4. An optional, explicitly-enabled legacy default fallback (off by
         default — leaving a client genuinely unresolved is safer than
         guessing).

    Returns (resolved_client_name, resolution_method). An empty string
    for resolved_client_name means "could not be safely resolved" — the
    caller must record this as a skipped/needs-review row, never guess.
    """
    explicit = (explicit_client_field or "").strip()
    if explicit:
        return explicit, "explicit_client_field"

    dept = (department or "").strip()
    dept_key = normalize_key(dept)

    if dept_key and dept_key in {normalize_key(name) for name in BENCH_DEPARTMENT_NAMES}:
        return bench_default_client_name, "bench_department_default"

    if dept_key and dept_key in known_client_names_normalized:
        return dept, "department_exact_match"

    if allow_default_fallback and default_client_name:
        return default_client_name, "default_client_fallback"

    return "", "not_resolved"


def remove_empty_values(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Drops any key whose value is None or an all-whitespace string. Used
    before every upsert so a blank/missing source field never overwrites
    an existing valid destination value — the caller's upsert must apply
    this to the payload and then only SET the keys that survive, leaving
    every other existing column untouched.
    """
    result: dict[str, Any] = {}
    for key, value in payload.items():
        if value is None:
            continue
        if isinstance(value, str) and value.strip() == "":
            continue
        result[key] = value
    return result
