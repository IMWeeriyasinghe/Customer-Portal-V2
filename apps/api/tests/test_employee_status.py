from app.services.employee_status import ACTIVE_STATUS_CANONICAL, is_active_status, normalize_employee_status


def test_normalizes_case_and_whitespace_variants():
    assert normalize_employee_status("Active") == "Active"
    assert normalize_employee_status("active") == "Active"
    assert normalize_employee_status("ACTIVE") == "Active"
    assert normalize_employee_status("  Active  ") == "Active"
    assert normalize_employee_status("InActive") == "Inactive"
    assert normalize_employee_status("terminated") == "Terminated"


def test_unknown_and_blank_statuses_are_not_active():
    assert normalize_employee_status("") == "Unknown"
    assert normalize_employee_status(None) == "Unknown"
    assert normalize_employee_status("OnLeave") == "Unknown"
    assert normalize_employee_status("garbage-value") == "Unknown"

    assert is_active_status("") is False
    assert is_active_status(None) is False
    assert is_active_status("OnLeave") is False


def test_is_active_status_matches_only_the_canonical_active_value():
    assert is_active_status("active") is True
    assert is_active_status(" ACTIVE ") is True
    assert is_active_status("Inactive") is False
    assert is_active_status("Terminated") is False
    assert ACTIVE_STATUS_CANONICAL == "Active"
