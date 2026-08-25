"""
Bounded retry+backoff wrapper for the scheduled BambooHR sync's *initial*
DB connection / sync-lock-acquisition step - specifically to survive an
Azure SQL Database serverless tier auto-pause/resume window.

Live Azure evidence showed sqlalchemy.exc.DBAPIError wrapping pyodbc SQL
error 40613 ("Database ... is not currently available. Please retry the
connection later") when a connection attempt lands while the serverless
database is resuming from auto-pause. Azure's own documented guidance for
this exact error is to retry with backoff - it is a genuinely transient
condition, not a real outage.

A second confirmed-transient signature was captured live on the very
first scheduled tick after this module was deployed: pyodbc.OperationalError
SQLSTATE HYT00 ("Login timeout expired") - the ODBC driver's own connect
call timing out while Azure SQL was still resuming, distinct from the
40613 the resumed-but-not-ready path returns. Same root cause
(serverless auto-pause), different symptom depending on how far the
resume got before the caller's own timeout won the race - both are
narrow, confirmed-transient additions to this allowlist, not a guess.

Deliberately narrow: only these two confirmed-transient signatures are
retried here. Authentication/authorization failures, schema errors, and
any other DBAPIError propagate immediately and are never retried - a
broad "retry every DB error" policy would silently mask real bugs and
turn a fast failure into a slow, confusing one.

`call_with_db_resume_retry` retries ONLY the callable it's given - it is
the caller's job to keep that callable scoped to "open a session and
acquire the lock", never the whole multi-stage sync pipeline, so a retry
here can never produce a duplicate SyncRun row or a duplicate
lock-acquisition side effect.
"""
import logging
import random
import re
import time
from collections.abc import Callable

logger = logging.getLogger(__name__)

# The confirmed-transient Azure SQL serverless auto-pause/resume error
# code (see module docstring). This is deliberately a small, explicit
# allowlist, not a guess at other "maybe transient" codes - extend it
# only against another confirmed-transient signature, the same way this
# one was confirmed against live evidence.
TRANSIENT_SQL_ERROR_CODES = frozenset({40613})

# ODBC SQLSTATEs confirmed transient by the same live-evidence bar as the
# numeric codes above - HYT00 ("Login timeout expired") was captured live
# during a scheduled tick racing a serverless auto-resume (see module
# docstring). Matched separately from TRANSIENT_SQL_ERROR_CODES because
# it's an alphanumeric SQLSTATE, not a numeric SQL Server error number.
#
# 08001 was captured live in Dev immediately after this retry wrapper was
# wired into the general connection path (app/core/db.py): a burst of
# concurrent requests (a staff-list page's several photo lookups firing
# in parallel) landed while the serverless database was still stabilizing
# right after a resume, and several got "TCP Provider: Error code 0x2746
# (10054)" / "Error code 0x68 (104)" - a forcibly-closed / reset
# connection, not a real network outage (unrelated, healthy requests
# succeeded seconds later). Same root cause (serverless auto-pause) as
# the other two entries, different failure shape because it's a fresh
# connection attempt racing the resume under concurrent load rather than
# a single serial one.
TRANSIENT_SQLSTATES = frozenset({"HYT00", "08001"})

# Reasonable, documented bounds - a real Azure SQL serverless resume
# typically completes within seconds; these bound the worst case without
# blocking a gunicorn worker (or an admin's manual-trigger request)
# indefinitely.
MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 2.0
MAX_TOTAL_WAIT_SECONDS = 120.0

_CODE_PATTERN = re.compile(r"\b(" + "|".join(str(c) for c in TRANSIENT_SQL_ERROR_CODES) + r")\b")
_SQLSTATE_PATTERN = re.compile(r"\b(" + "|".join(TRANSIENT_SQLSTATES) + r")\b")


def is_transient_azure_sql_error(exc: BaseException) -> bool:
    """
    True only for a confirmed-transient Azure SQL auto-pause/resume
    signature (error 40613, or ODBC SQLSTATE HYT00 "Login timeout
    expired"). Everything else - including every other DBAPIError (auth
    failure, schema error, constraint violation, a plain programming
    error) - returns False and must be left to propagate unretried.

    Matches on message text alone (not exception type): a SQLAlchemy
    session/query raises this wrapped in DBAPIError (exc.orig is the raw
    driver error), but a raw pyodbc.Error/OperationalError - e.g. from a
    "do_connect" hook calling dialect.dbapi.connect() directly, below
    where SQLAlchemy wraps anything - carries the identical message text
    unwrapped. Gating on isinstance(exc, DBAPIError) would silently skip
    that second, equally-transient case.
    """
    message = str(getattr(exc, "orig", exc))
    return _CODE_PATTERN.search(message) is not None or _SQLSTATE_PATTERN.search(message) is not None


def call_with_db_resume_retry[T](
    fn: Callable[[], T],
    *,
    cleanup: Callable[[], None] | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    backoff_base_seconds: float = BACKOFF_BASE_SECONDS,
    max_total_wait_seconds: float = MAX_TOTAL_WAIT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """
    Calls fn() with bounded retry + exponential backoff + jitter,
    retrying ONLY when fn() raises a confirmed-transient Azure SQL
    auto-pause/resume error (is_transient_azure_sql_error). Any other
    exception propagates on the very first attempt, unretried.

    fn must be safe to call more than once - this is meant to wrap ONLY
    a connection/lock-acquisition step, never a whole sync pipeline.
    `cleanup`, if given, runs after every FAILED attempt (before the
    next retry and before the final re-raise) so a caller can
    close/dispose a partially-opened session/connection without leaking
    it - it is never called after a successful attempt.

    Never logs the underlying exception text (which could, in principle,
    embed connection details) - only a fixed, sanitized error category,
    the attempt number, and the computed backoff delay.
    """
    total_waited = 0.0
    last_error: BaseException | None = None
    attempt = 0

    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if not is_transient_azure_sql_error(exc):
                raise

            last_error = exc
            if cleanup is not None:
                try:
                    cleanup()
                except Exception:
                    logger.warning(
                        "db_resume_retry: cleanup after a failed attempt itself raised.", exc_info=True
                    )

            if attempt >= max_attempts:
                break

            delay = backoff_base_seconds * (2 ** (attempt - 1)) + random.uniform(0, backoff_base_seconds)
            remaining_budget = max_total_wait_seconds - total_waited
            delay = min(delay, remaining_budget)
            if delay <= 0:
                break

            logger.warning(
                "DB connection attempt %s/%s failed (error category=transient_db_unavailable); "
                "retrying in %.1fs.",
                attempt, max_attempts, delay,
            )
            sleep(delay)
            total_waited += delay

    logger.error(
        "DB connection failed after %s attempt(s), giving up (error category=transient_db_unavailable).",
        attempt,
    )
    if last_error is None:
        raise RuntimeError("call_with_db_resume_retry: exhausted with no recorded error - this is a bug.")
    raise last_error
