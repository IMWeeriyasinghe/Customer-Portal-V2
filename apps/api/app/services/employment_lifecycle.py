"""
Employee employment-lifecycle state - a genuinely separate concept from
Client.classification (app/services/client_classification.py), which is
about WHICH CLIENT an employee belongs to, never about whether they have
actually started work yet.

This module is the single source of truth for the "confirmed future
starter" eligibility rule (business requirement: identify confirmed
future hires without importing every inactive BambooHR employee). It is
consulted at the sync/source-normalization layer
(app/integrations/bamboo/source.py) to decide which non-Active employees
are nonetheless eligible for platform persistence, alongside the
existing Active-only rule.

States:
  ACTIVE          - BambooHR status is confirmed Active (the existing,
                     unchanged rule).
  FUTURE_STARTER  - status is NOT confirmed Active, but a valid,
                     parseable hire_date exists and is strictly later
                     than "today" (the sync run's own as_of date, so the
                     whole pipeline shares one consistent notion of
                     "today" rather than mixing UTC/local/wall-clock
                     reads - see build_sync_input's as_of parameter).
                     Never inferred from a merely-blank/incomplete
                     record - only a genuine future hire_date qualifies.
  INACTIVE        - a confirmed non-Active status (Inactive/Terminated)
                     with no qualifying future hire_date. Never persisted
                     (unchanged active-employees-only behavior).
  UNKNOWN         - status could not be positively resolved and there is
                     no qualifying future hire_date either. Never
                     persisted, never guessed into FUTURE_STARTER.

A Terminated status is NEVER eligible for FUTURE_STARTER even if
hire_date happens to be in the future - a terminated record already
represents employment that has ended; a conflicting future hire_date on
such a record is a data anomaly to leave excluded and unresolved, never
an eligibility signal to trust.
"""
from datetime import date

from app.services.employee_status import is_active_status, normalize_employee_status

ACTIVE = "ACTIVE"
FUTURE_STARTER = "FUTURE_STARTER"
INACTIVE = "INACTIVE"
UNKNOWN = "UNKNOWN"

LIFECYCLE_STATES = (ACTIVE, FUTURE_STARTER, INACTIVE, UNKNOWN)

# Only these two states are ever eligible for platform persistence - the
# active-employees-only architecture (docs/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md)
# still excludes ordinary INACTIVE/UNKNOWN employees entirely, this just
# widens the eligible set by exactly one well-evidenced case.
PERSISTABLE_STATES = (ACTIVE, FUTURE_STARTER)

_TERMINATED = "Terminated"


def resolve_employment_lifecycle_state(
    *, status: str | None, hire_date: date | None, as_of: date
) -> str:
    if is_active_status(status):
        return ACTIVE

    canonical = normalize_employee_status(status)
    if canonical == _TERMINATED:
        # Never eligible for FUTURE_STARTER regardless of hire_date - see
        # module docstring.
        return INACTIVE

    if hire_date is not None and hire_date > as_of:
        return FUTURE_STARTER

    return INACTIVE if canonical == "Inactive" else UNKNOWN


__all__ = [
    "ACTIVE",
    "FUTURE_STARTER",
    "INACTIVE",
    "LIFECYCLE_STATES",
    "PERSISTABLE_STATES",
    "UNKNOWN",
    "resolve_employment_lifecycle_state",
]
