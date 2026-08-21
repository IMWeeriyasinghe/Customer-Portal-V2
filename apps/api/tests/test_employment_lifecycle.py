from datetime import date

from app.services.employment_lifecycle import (
    ACTIVE,
    FUTURE_STARTER,
    INACTIVE,
    UNKNOWN,
    resolve_employment_lifecycle_state,
)

TODAY = date(2026, 8, 21)


def test_active_status_with_no_hire_date_resolves_active():
    assert resolve_employment_lifecycle_state(status="Active", hire_date=None, as_of=TODAY) == ACTIVE


def test_active_status_with_a_past_hire_date_resolves_active():
    assert resolve_employment_lifecycle_state(status="Active", hire_date=date(2020, 1, 1), as_of=TODAY) == ACTIVE


def test_active_status_with_a_future_hire_date_resolves_future_starter_not_active():
    """The explicit precedence rule: a future hire date always wins over
    a generic source 'Active' value for display purposes - BambooHR
    status = Active, hire date = future date, portal display = Future
    Starter, never the normal Active badge."""
    result = resolve_employment_lifecycle_state(status="Active", hire_date=date(2026, 9, 1), as_of=TODAY)
    assert result == FUTURE_STARTER


def test_confirmed_future_hire_date_resolves_future_starter():
    assert (
        resolve_employment_lifecycle_state(status="Inactive", hire_date=date(2026, 9, 1), as_of=TODAY)
        == FUTURE_STARTER
    )


def test_start_date_tomorrow_is_a_future_starter():
    tomorrow = date(2026, 8, 22)
    assert resolve_employment_lifecycle_state(status="Inactive", hire_date=tomorrow, as_of=TODAY) == FUTURE_STARTER


def test_start_date_today_is_not_a_future_starter():
    """Strictly greater than as_of - a hire_date of today means they
    should already be starting, not still 'future'."""
    assert resolve_employment_lifecycle_state(status="Inactive", hire_date=TODAY, as_of=TODAY) == INACTIVE
    assert resolve_employment_lifecycle_state(status="Active", hire_date=TODAY, as_of=TODAY) == ACTIVE


def test_ordinary_inactive_employee_with_no_hire_date_stays_inactive():
    assert resolve_employment_lifecycle_state(status="Inactive", hire_date=None, as_of=TODAY) == INACTIVE


def test_ordinary_inactive_employee_with_a_past_hire_date_stays_inactive():
    result = resolve_employment_lifecycle_state(status="Inactive", hire_date=date(2020, 1, 1), as_of=TODAY)
    assert result == INACTIVE


def test_terminated_never_becomes_future_starter_even_with_a_future_hire_date():
    """A Terminated record with a future hire_date is a data anomaly to
    leave excluded, never eligibility evidence to trust - checked before
    hire_date, the one exception to the future-date-takes-precedence
    rule."""
    assert (
        resolve_employment_lifecycle_state(status="Terminated", hire_date=date(2026, 12, 1), as_of=TODAY)
        == INACTIVE
    )


def test_unknown_status_with_no_qualifying_hire_date_is_unknown():
    assert resolve_employment_lifecycle_state(status="", hire_date=None, as_of=TODAY) == UNKNOWN
    assert resolve_employment_lifecycle_state(status=None, hire_date=None, as_of=TODAY) == UNKNOWN


def test_unknown_status_with_a_future_hire_date_still_qualifies_as_future_starter():
    """Missing/unrecognized status text alone must not block eligibility
    when a genuine future hire_date is present - the hire_date IS the
    reliable evidence, not the status text."""
    assert (
        resolve_employment_lifecycle_state(status="", hire_date=date(2026, 9, 1), as_of=TODAY) == FUTURE_STARTER
    )


def test_blank_or_whitespace_status_never_raises():
    assert resolve_employment_lifecycle_state(status="   ", hire_date=None, as_of=TODAY) == UNKNOWN


def test_none_hire_date_is_handled_safely_never_raises():
    for status in ("Active", "Inactive", "Terminated", "", None, "garbage-status-text"):
        # Never raises regardless of status - a blank/malformed/missing
        # hire_date is always treated as "no evidence", never a crash.
        resolve_employment_lifecycle_state(status=status, hire_date=None, as_of=TODAY)


def test_unrecognized_status_text_with_a_past_hire_date_is_unknown_not_guessed():
    result = resolve_employment_lifecycle_state(status="OnLeave", hire_date=date(2020, 1, 1), as_of=TODAY)
    assert result == UNKNOWN
