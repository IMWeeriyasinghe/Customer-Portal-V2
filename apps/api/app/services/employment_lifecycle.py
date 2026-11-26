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

Single documented business-date rule: "today" is always the sync run's
own `as_of` date (a plain, timezone-naive `date`, derived once from
`datetime.now(UTC).date()` in build_sync_input - see its own docstring).
hire_date is likewise always a plain `date` (BambooHR returns a calendar
date, never a timestamp, for this field). Comparing two naive `date`
values is always well-defined - there is no timezone-aware/naive mixing
possible here, by construction, so long as every caller keeps passing
`as_of` through rather than calling date.today()/datetime.now() itself.

States:
  ACTIVE          - BambooHR status is confirmed Active AND there is no
                     qualifying future hire_date (see precedence below).
  FUTURE_STARTER  - a valid, parseable hire_date exists and is strictly
                     later than as_of ("today"). This takes precedence
                     over a confirmed Active status - a hire recorded as
                     Active in BambooHR ahead of their actual start date
                     is still displayed as a future starter, never as an
                     ordinary active employee (an explicit business
                     requirement: "a future hire date must take
                     precedence over the generic source 'Active' value
                     for display purposes"). Never inferred from a
                     merely-blank/incomplete record - only a genuine
                     future hire_date qualifies, regardless of what
                     other fields (email/job title/M365) are missing.
                     A Terminated status is the one exception - see
                     below.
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
an eligibility signal to trust. This is the one case where a confirmed
non-Active status is checked BEFORE hire_date rather than after.

hire_date == as_of (starting exactly "today") is NOT a future starter -
"future" is strictly greater-than, matching the requirement's own wording
("later than the current business date"); an employee whose start date
has arrived resolves via their ordinary BambooHR status instead.
"""
from datetime import date

from app.services.employee_status import normalize_employee_status

ACTIVE = "ACTIVE"
FUTURE_STARTER = "FUTURE_STARTER"
INACTIVE = "INACTIVE"
UNKNOWN = "UNKNOWN"

LIFECYCLE_STATES = (ACTIVE, FUTURE_STARTER, INACTIVE, UNKNOWN)

# Only these two states are ever eligible for platform persistence - the
# active-employees-only architecture (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md)
# still excludes ordinary INACTIVE/UNKNOWN employees entirely, this just
# widens the eligible set by exactly one well-evidenced case.
PERSISTABLE_STATES = (ACTIVE, FUTURE_STARTER)

_TERMINATED = "Terminated"
_INACTIVE = "Inactive"


def resolve_employment_lifecycle_state(
    *, status: str | None, hire_date: date | None, as_of: date
) -> str:
    canonical = normalize_employee_status(status)

    if canonical == _TERMINATED:
        # Checked before hire_date on purpose - see module docstring.
        return INACTIVE

    if hire_date is not None and hire_date > as_of:
        # Takes precedence over a confirmed Active status - see module
        # docstring's FUTURE_STARTER precedence rule.
        return FUTURE_STARTER

    if canonical == "Active":
        return ACTIVE

    return INACTIVE if canonical == _INACTIVE else UNKNOWN


__all__ = [
    "ACTIVE",
    "FUTURE_STARTER",
    "INACTIVE",
    "LIFECYCLE_STATES",
    "PERSISTABLE_STATES",
    "UNKNOWN",
    "resolve_employment_lifecycle_state",
]
