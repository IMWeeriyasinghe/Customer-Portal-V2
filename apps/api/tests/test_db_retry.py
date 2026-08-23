"""
app/services/sync/db_retry.py - the bounded retry/backoff wrapper for the
scheduled sync's DB connection/lock-acquisition step, specifically for
Azure SQL's confirmed-transient 40613 ("Database ... is not currently
available") auto-pause/resume error.
"""
import pytest
from sqlalchemy.exc import DBAPIError

from app.services.sync.db_retry import call_with_db_resume_retry, is_transient_azure_sql_error


def _transient_error(code: int = 40613) -> DBAPIError:
    return DBAPIError(
        "statement",
        {},
        Exception(
            f"('{code}', \"[{code}] [Microsoft][ODBC Driver 18 for SQL Server]"
            f"Database 'x' on server 'y' is not currently available. Please retry the "
            f"connection later. ({code})\")"
        ),
    )


def _non_transient_dbapi_error() -> DBAPIError:
    return DBAPIError(
        "statement", {}, Exception("('28000', \"[28000] Login failed for user 'x'. (18456)\")")
    )


def _login_timeout_error() -> DBAPIError:
    # Captured live: pyodbc.OperationalError raised by the ODBC driver's
    # own connect call timing out while Azure SQL was still resuming from
    # auto-pause - a second confirmed-transient signature distinct from
    # 40613 (see module docstring).
    return DBAPIError(
        "statement",
        {},
        Exception(
            "('HYT00', '[HYT00] [Microsoft][ODBC Driver 18 for SQL Server]"
            "Login timeout expired (0) (SQLDriverConnect)')"
        ),
    )


def test_is_transient_azure_sql_error_detects_40613():
    assert is_transient_azure_sql_error(_transient_error()) is True


def test_is_transient_azure_sql_error_detects_login_timeout():
    assert is_transient_azure_sql_error(_login_timeout_error()) is True


def test_is_transient_azure_sql_error_rejects_other_dbapi_errors():
    assert is_transient_azure_sql_error(_non_transient_dbapi_error()) is False


def test_is_transient_azure_sql_error_rejects_non_dbapi_exceptions():
    assert is_transient_azure_sql_error(ValueError("boom")) is False
    assert is_transient_azure_sql_error(ConnectionError("network gone")) is False


def test_retries_then_succeeds():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _transient_error()
        return "ok"

    result = call_with_db_resume_retry(fn, sleep=lambda s: None)
    assert result == "ok"
    assert calls["n"] == 3


def test_succeeds_on_first_attempt_without_sleeping():
    sleeps = []

    def fn():
        return "ok"

    result = call_with_db_resume_retry(fn, sleep=lambda s: sleeps.append(s))
    assert result == "ok"
    assert sleeps == []


def test_calls_cleanup_after_every_failed_attempt_but_not_after_success():
    cleanup_calls = []
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _transient_error()
        return "ok"

    call_with_db_resume_retry(fn, cleanup=lambda: cleanup_calls.append(True), sleep=lambda s: None)
    assert len(cleanup_calls) == 2  # two failed attempts before the third succeeds


def test_exhausts_and_raises_last_error():
    def fn():
        raise _transient_error()

    with pytest.raises(DBAPIError):
        call_with_db_resume_retry(fn, max_attempts=3, sleep=lambda s: None)


def test_exhaustion_calls_cleanup_on_every_attempt_including_the_last():
    cleanup_calls = []

    def fn():
        raise _transient_error()

    with pytest.raises(DBAPIError):
        call_with_db_resume_retry(
            fn, max_attempts=3, cleanup=lambda: cleanup_calls.append(True), sleep=lambda s: None
        )
    assert len(cleanup_calls) == 3


def test_non_transient_error_propagates_immediately_without_retry():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        raise _non_transient_dbapi_error()

    with pytest.raises(DBAPIError):
        call_with_db_resume_retry(fn, sleep=lambda s: None)
    assert calls["n"] == 1  # never retried


def test_non_transient_error_does_not_invoke_cleanup():
    """cleanup is a "prepare for a retry" hook - it must not run on a path that never retries."""
    cleanup_calls = []

    def fn():
        raise _non_transient_dbapi_error()

    with pytest.raises(DBAPIError):
        call_with_db_resume_retry(fn, cleanup=lambda: cleanup_calls.append(True), sleep=lambda s: None)
    assert cleanup_calls == []


def test_arbitrary_non_dbapi_exception_propagates_immediately():
    def fn():
        raise ValueError("some unrelated programming error")

    with pytest.raises(ValueError):
        call_with_db_resume_retry(fn, sleep=lambda s: None)


def test_backoff_is_bounded_by_max_total_wait():
    sleeps = []

    def fn():
        raise _transient_error()

    with pytest.raises(DBAPIError):
        call_with_db_resume_retry(
            fn,
            max_attempts=10,
            backoff_base_seconds=30.0,
            max_total_wait_seconds=10.0,
            sleep=lambda s: sleeps.append(s),
        )
    assert sum(sleeps) <= 10.0


def test_cleanup_error_does_not_mask_the_retry_and_is_swallowed():
    """A broken cleanup callback must never prevent the retry loop from continuing."""
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if calls["n"] < 2:
            raise _transient_error()
        return "ok"

    def _broken_cleanup():
        raise RuntimeError("cleanup itself is broken")

    result = call_with_db_resume_retry(fn, cleanup=_broken_cleanup, sleep=lambda s: None)
    assert result == "ok"
