"""
Display-safe sync error text (v2.30.0).

``SyncRun.sanitized_error`` holds ``str(exc)`` from the orchestrator - scrubbed
of the BambooHR API key, but it can still carry a raw SQLAlchemy/pyodbc
message: SQL text, constraint and table names, the database server/name, an
email address in a bound parameter. That stored text is kept untouched as the
diagnostic record; nothing here ever writes to the database.

- ``summarize_sync_error`` maps it to one concise, fixed sentence that is safe
  for any viewer of the sync pages (``sync.view``). The output is always one
  of the fixed strings below - never a fragment of the input.
- ``redact_sync_error`` returns a redacted version of the raw text for the
  restricted detail view (``sync.run`` holders only): connection strings,
  server/database names, emails, tokens, SQL statements and constraint/object
  names are replaced, and it is truncated.
"""

import re

GENERIC_SUMMARY = "Synchronisation failed - see the API logs for details"

# Ordered: the first matching rule wins. Each pattern is matched
# case-insensitively against the raw text; the summary is a fixed string.
_RULES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), summary)
    for pattern, summary in (
        (
            r"^lock_lost|sync lock (was )?lost|lost (the )?sync lock",
            "Another synchronisation took over the sync lock; this run's changes were rolled back",
        ),
        (r"synthetic (test )?data", "Synchronisation blocked: synthetic test data is present"),
        (
            r"unique constraint|unique key|duplicate key|integrityerror|foreign key|check constraint|"
            r"constraint|cannot insert (the value )?null|not null constraint",
            "Database constraint conflict while saving employee data",
        ),
        (r"deadlock", "Database deadlock while saving data; the run was rolled back"),
        (
            r"login timeout|communication link|"
            r"operationalerror|could not connect|unable to connect|"
            r"database .* (is )?(paused|not currently available)|"
            r"40613|tcp provider",
            "Database connection unavailable during synchronisation",
        ),
        (
            r"string or binary data would be truncated|data too long|truncat",
            "Employee data exceeded a database field length",
        ),
        (
            r"programmingerror|invalid (column|object) name|syntax error|no such (table|column)",
            "Database schema mismatch during synchronisation",
        ),
        (
            r"connection (was )?(refused|reset|closed|aborted)|connecterror|name resolution",
            "Network connection failed during synchronisation",
        ),
        (
            r"\b401\b|unauthori[sz]ed|\b403\b|forbidden",
            "BambooHR rejected the credentials (authentication failed)",
        ),
        (r"\b429\b|rate limit|too many requests", "BambooHR rate limit reached; try again later"),
        (r"timed? ?out|timeout", "BambooHR request timed out"),
        (r"\b5\d\d\b|bamboo", "BambooHR request failed"),
    )
)


def summarize_sync_error(raw: str | None) -> str | None:
    """A fixed, display-safe sentence for a stored run error (None when empty)."""
    text = (raw or "").strip()
    if not text:
        return None
    for pattern, summary in _RULES:
        if pattern.search(text):
            return summary
    return GENERIC_SUMMARY


_DETAIL_MAX = 600
_REDACTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Connection strings / key=value secrets (Server=...;Database=...;Pwd=...).
    (
        re.compile(
            r"\b(server|data source|address|addr|database|initial catalog|uid|user id|pwd|password|"
            r"accountkey|sharedaccesssignature|sig|token|api[_-]?key|secret|authentication)\s*[=:]\s*[^;,\s)\]]+",
            re.IGNORECASE,
        ),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s'\"]+", re.IGNORECASE), "[URL REDACTED]"),
    (re.compile(r"\bbearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*"), "[TOKEN REDACTED]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL REDACTED]"),
    (
        re.compile(
            r"\b[\w.-]+\.(database\.windows\.net|blob\.core\.windows\.net|vault\.azure\.net)\b", re.IGNORECASE
        ),
        "[HOST REDACTED]",
    ),
    # SQLAlchemy "[SQL: ...]" / "[parameters: ...]" blocks and the background link.
    (re.compile(r"\[SQL:.*?\](?=\s*(\[|\(|$))", re.IGNORECASE | re.DOTALL), "[SQL REDACTED]"),
    (re.compile(r"\[parameters:.*?\](?=\s*(\[|\(|$))", re.IGNORECASE | re.DOTALL), "[PARAMETERS REDACTED]"),
    (re.compile(r"\(Background on this error at:[^)]*\)", re.IGNORECASE), ""),
    # DB-API driver / vendor prefixes: "(pyodbc.IntegrityError)" -> "(IntegrityError)",
    # "[23000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]" -> "".
    (re.compile(r"\((?:pyodbc|sqlite3|psycopg2?|pymssql)\.(\w+)\)", re.IGNORECASE), r"(\1)"),
    (re.compile(r"(?:\[[^\[\]]{1,60}\]\s*)+(?=[A-Z])"), ""),
    # Constraint / object / database names quoted by SQL Server and SQLite.
    (
        re.compile(
            r"(constraint|object|database|table|index|column)\s+(name\s+)?['\"][^'\"]+['\"]", re.IGNORECASE
        ),
        r"\1 [NAME REDACTED]",
    ),
    (re.compile(r"\b(UQ|PK|FK|IX|CK|DF)_[A-Za-z0-9_]+"), "[NAME REDACTED]"),
    (re.compile(r"\b(dbo|sys)\.[A-Za-z0-9_.]+", re.IGNORECASE), "[NAME REDACTED]"),
    (re.compile(r"duplicate key value is \([^)]*\)", re.IGNORECASE), "duplicate key value is ([REDACTED])"),
    (re.compile(r"\b[a-z0-9]{24,}\b", re.IGNORECASE), "[REDACTED]"),
    # Stack trace frames.
    (re.compile(r"Traceback \(most recent call last\):.*", re.DOTALL), "[TRACEBACK REDACTED]"),
    (re.compile(r'File "[^"]+", line \d+[^\n]*'), "[FRAME REDACTED]"),
)


def redact_sync_error(raw: str | None) -> str | None:
    """A redacted, truncated form of the stored error for the restricted detail view."""
    text = (raw or "").strip()
    if not text:
        return None
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:_DETAIL_MAX] + ("…" if len(text) > _DETAIL_MAX else "")
