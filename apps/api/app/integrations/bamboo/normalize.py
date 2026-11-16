"""
Pure BambooHR field-normalization helpers, ported (re-implemented, not
copy-pasted — FLOW.md §7) from the legacy sync service's proven alias/
label/normalized field-matching logic (app/sync_employees.py::
bamboo_get_value in the legacy repo). BambooHR custom reports can return
the same field as a numeric field ID ("4561"), an alias ("customClientName"),
or a display label ("Client Name") depending on tenant configuration and
report definition — this module resolves any of those forms without the
caller needing to know which one a given tenant uses.
"""
from typing import Any


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def normalize_text(value: Any) -> str:
    """Lowercase, alphanumeric-only — used for resilient field-name and client-name comparison."""
    text = clean_text(value).lower()
    return "".join(ch for ch in text if ch.isalnum())


def bamboo_get_value(row: dict, *keys: str) -> str:
    """
    Looks up any of `keys` in `row` using, in order: exact match,
    case-insensitive match, normalized (alphanumeric-only) match. Returns
    "" if none match — callers must treat "" as "field not present",
    never as an authoritative blank value to write (see
    remove_empty_payload_values in app/integrations/bamboo/upsert_rules.py).
    """
    if not isinstance(row, dict):
        return ""

    for key in keys:
        if key and str(key) in row:
            return row.get(str(key))

    lower_map = {str(k).strip().lower(): k for k in row}
    for key in keys:
        key_lower = str(key).strip().lower()
        if key_lower in lower_map:
            return row.get(lower_map[key_lower])

    normalized_map = {normalize_text(k): k for k in row}
    for key in keys:
        key_normalized = normalize_text(key)
        if key_normalized in normalized_map:
            return row.get(normalized_map[key_normalized])

    return ""


def parse_bool(value: Any) -> bool | None:
    text = clean_text(value).lower()
    if text in ("true", "1", "yes", "y"):
        return True
    if text in ("false", "0", "no", "n"):
        return False
    return None


def to_number_or_none(value: Any) -> float | None:
    """Like to_number_or_zero, but a blank/unparseable value is None, never a fabricated 0."""
    text = clean_text(value).replace(",", "")
    if not text:
        return None
    try:
        return round(float(text), 2)
    except ValueError:
        return None


def to_number_or_zero(value: Any) -> float:
    text = clean_text(value).replace(",", "")
    if not text:
        return 0.0
    try:
        return round(float(text), 2)
    except ValueError:
        return 0.0
