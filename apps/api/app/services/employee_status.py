"""
Canonical BambooHR employment-status handling.

Bamboo's own `status` field value can arrive with inconsistent casing or
incidental whitespace ("Active", "active", "ACTIVE ", ...). Every place in
this codebase that decides whether an employee is operationally active
must go through `is_active_status` so that decision is made exactly once,
consistently. Unknown/blank/unrecognized values are never treated as
active - a status this code doesn't recognize is a reason to exclude the
employee from the active projection, not a reason to guess.
"""

_ACTIVE = "Active"
_INACTIVE = "Inactive"
_TERMINATED = "Terminated"
_UNKNOWN = "Unknown"

_CANONICAL_BY_NORMALIZED = {
    "active": _ACTIVE,
    "inactive": _INACTIVE,
    "terminated": _TERMINATED,
}


def normalize_employee_status(raw: str | None) -> str:
    """Trims whitespace and maps case-insensitively onto a small canonical
    vocabulary. Anything not recognized becomes "Unknown" rather than
    being passed through as-is, so downstream code never has to guess at
    arbitrary Bamboo status text."""
    if not raw:
        return _UNKNOWN
    key = raw.strip().lower()
    return _CANONICAL_BY_NORMALIZED.get(key, _UNKNOWN)


def is_active_status(raw: str | None) -> bool:
    """The single shared predicate for "is this employee operationally
    active". Blank/unrecognized statuses are never active."""
    return normalize_employee_status(raw) == _ACTIVE


# Alias - UAT remediation round 2 introduces two more predicates
# (is_confirmed_inactive/is_unknown_status) alongside this one, so the
# three read as a matched set at call sites: is_operationally_active /
# is_confirmed_inactive / is_unknown_status.
is_operationally_active = is_active_status


def is_confirmed_inactive(raw: str | None) -> bool:
    """True only for a status that positively, recognizably maps to a
    non-active BambooHR employment state (Inactive/Terminated) - this is
    the ONLY predicate that may ever feed physical-deletion eligibility
    (app/services/employee_cleanup.py). An unrecognized/blank status is
    never "confirmed" inactive - see is_unknown_status."""
    return normalize_employee_status(raw) in (_INACTIVE, _TERMINATED)


def is_unknown_status(raw: str | None) -> bool:
    """True when the status couldn't be positively resolved either way -
    blank, or text outside the recognized vocabulary. Excluded from every
    operational surface (is_operationally_active is already False for
    these), but never purge-eligible: the row is kept for investigation/
    a future sync to resolve, and is reported as a data-quality exception,
    not silently dropped or silently treated as safe to delete."""
    return normalize_employee_status(raw) == _UNKNOWN


# The canonical value written to Employee.status for an active employee
# (app/integrations/bamboo/source.py) - safe to use directly in a SQL
# `Employee.status == ACTIVE_STATUS_CANONICAL` filter since every write
# path canonicalizes through normalize_employee_status/is_active_status
# before persisting. Keeping one literal here (rather than each caller
# re-typing "Active") is what keeps the write side and every read-side
# filter provably in agreement.
ACTIVE_STATUS_CANONICAL = _ACTIVE

# The two recognized non-active canonical values - used directly in a SQL
# `Employee.status.in_(CONFIRMED_INACTIVE_STATUSES)` filter, same
# provably-in-agreement reasoning as ACTIVE_STATUS_CANONICAL above.
CONFIRMED_INACTIVE_STATUSES = (_INACTIVE, _TERMINATED)
