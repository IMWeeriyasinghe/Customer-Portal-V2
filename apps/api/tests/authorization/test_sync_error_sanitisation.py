"""
v2.30.0: sync error text shown in the UI is a fixed display-safe summary -
never raw SQL, constraint/database names, stack traces or emails. The stored
SyncRun.sanitized_error stays untouched; a redacted detail is returned only to
sync.run holders.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import Settings
from app.models.rbac import UserPermissionGrant
from app.models.sync import SOURCE_SCHEDULED, SyncRun
from app.services.scheduler import resolve_bamboo_sync_schedule
from app.services.sync.error_summary import GENERIC_SUMMARY, redact_sync_error, summarize_sync_error
from app.services.sync.schedule_status import short_frequency

RAW_SQL_ERROR = (
    "(pyodbc.IntegrityError) ('23000', \"[23000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]"
    "Violation of UNIQUE KEY constraint 'UQ_employees_email_normalized'. Cannot insert duplicate key in "
    "object 'dbo.employees'. The duplicate key value is (jane.doe@contoso-synthetic.test). (2627)\") "
    "[SQL: INSERT INTO employees (id, email_normalized) VALUES (?, ?)] "
    "[parameters: ('8d0c', 'jane.doe@contoso-synthetic.test')] "
    "(Background on this error at: https://sqlalche.me/e/20/gkpj) "
    "Server=tcp:cpv2-dev-sql.database.windows.net,1433;Database=cpv2-dev-db;Pwd=hunter2;"
)
TRACEBACK = 'Traceback (most recent call last):\n  File "/home/site/app/x.py", line 3, in f\nKeyError: boom'
FORBIDDEN_FRAGMENTS = (
    "UQ_employees_email_normalized",
    "dbo.employees",
    "INSERT INTO",
    "jane.doe@",
    "cpv2-dev-sql",
    "cpv2-dev-db",
    "hunter2",
    "pyodbc",
    "ODBC Driver",
    "Traceback",
    "/home/site",
    "sqlalche.me",
)


@pytest.mark.parametrize(
    ("raw", "summary"),
    [
        (RAW_SQL_ERROR, "Database constraint conflict while saving employee data"),
        (
            "sqlite3.IntegrityError: NOT NULL constraint failed: employees.email",
            "Database constraint conflict while saving employee data",
        ),
        (
            "lock_lost: another holder took the sync lock",
            "Another synchronisation took over the sync lock; this run's changes were rolled back",
        ),
        (
            "(pyodbc.OperationalError) Login timeout expired",
            "Database connection unavailable during synchronisation",
        ),
        (
            "Transaction (Process ID 61) was deadlocked on lock resources",
            "Database deadlock while saving data; the run was rolled back",
        ),
        (
            "String or binary data would be truncated in table 'dbo.x'",
            "Employee data exceeded a database field length",
        ),
        ("BambooHR returned 401 Unauthorized", "BambooHR rejected the credentials (authentication failed)"),
        ("BambooHR returned 429", "BambooHR rate limit reached; try again later"),
        ("BambooHR timeout", "BambooHR request timed out"),
        ("BambooHR returned 503", "BambooHR request failed"),
        ("httpx.ConnectError: connection refused", "Network connection failed during synchronisation"),
        (TRACEBACK, GENERIC_SUMMARY),
        ("", None),
        (None, None),
    ],
)
def test_summary_is_fixed_and_concise(raw, summary):
    assert summarize_sync_error(raw) == summary


def test_summary_never_echoes_input():
    out = summarize_sync_error(RAW_SQL_ERROR + TRACEBACK)
    for fragment in FORBIDDEN_FRAGMENTS:
        assert fragment not in out


def test_redacted_detail_strips_identifiers_secrets_and_traces():
    out = redact_sync_error(RAW_SQL_ERROR + " " + TRACEBACK + " Bearer abc.def.ghi")
    for fragment in (*FORBIDDEN_FRAGMENTS, "abc.def.ghi"):
        assert fragment not in out, fragment
    assert "Violation of UNIQUE KEY constraint" in out  # still useful to an operator
    assert len(out) <= 601
    assert redact_sync_error("") is None


def test_short_frequency_from_configuration():
    def freq(**over):
        trigger, *_ = resolve_bamboo_sync_schedule(Settings(environment="test", database_url="sqlite://", **over))
        return short_frequency(trigger)

    assert freq(bamboo_sync_cron_hour="*", bamboo_sync_cron_minute="0,30") == "Every 30 minutes"
    assert freq(bamboo_sync_cron_hour="0,6,12,18", bamboo_sync_cron_minute="0") == "Every 6 hours"
    assert freq(bamboo_sync_cron_hour="3", bamboo_sync_cron_minute="15") == "Daily at 03:15 UTC"


def _settings() -> Settings:
    return Settings(
        environment="test",
        database_url="sqlite:///:memory:",
        bamboo_company_domain="tenant",
        bamboo_api_key="irrelevant",
        bamboo_sync_scheduler_enabled=True,
        enable_bamboo_sync_writes=True,
    )


@pytest.fixture
def failed_run(seeded):
    db = seeded["db"]
    started = datetime.now(UTC) - timedelta(hours=1)
    run = SyncRun(
        correlation_id=uuid.uuid4().hex,
        status="FAILED",
        mode="LIVE",
        source=SOURCE_SCHEDULED,
        started_at=started,
        completed_at=started + timedelta(minutes=1),
        step_results={},
        sanitized_error=RAW_SQL_ERROR,
    )
    db.add(run)
    db.commit()
    return run


@pytest.fixture
def configured():
    import app.api.v1.admin as admin_module
    from app.main import app

    app.dependency_overrides[admin_module.get_settings] = lambda: _settings()
    yield


def _assert_no_leak(text: str):
    for fragment in FORBIDDEN_FRAGMENTS:
        assert fragment not in text, fragment


def test_status_endpoint_does_not_leak(client_factory, failed_run, configured):
    resp = client_factory("admin").get("/api/v1/admin/sync-status")
    assert resp.status_code == 200
    _assert_no_leak(resp.text)
    assert (
        resp.json()["last_failure"]["error_preview"] == "Database constraint conflict while saving employee data"
    )


def test_history_for_viewer_has_summary_only(client_factory, seeded, failed_run):
    db = seeded["db"]
    db.add(UserPermissionGrant(user_id=seeded["users"]["diji_bp"].id, permission_key="sync.view", reason="test"))
    db.commit()
    resp = client_factory("diji_bp").get("/api/v1/admin/sync-runs")
    assert resp.status_code == 200, resp.text
    _assert_no_leak(resp.text)
    row = resp.json()[0]
    assert (
        row["sanitized_error"] == row["error_summary"] == "Database constraint conflict while saving employee data"
    )
    assert row["error_detail"] is None
    # The stored diagnostic record is untouched.
    db.refresh(failed_run)
    assert failed_run.sanitized_error == RAW_SQL_ERROR


def test_history_for_operator_has_redacted_detail(client_factory, failed_run):
    resp = client_factory("admin").get("/api/v1/admin/sync-runs")
    assert resp.status_code == 200
    _assert_no_leak(resp.text)
    assert "Violation of UNIQUE KEY constraint" in resp.json()[0]["error_detail"]


def test_audit_timeline_does_not_leak(client_factory, failed_run):
    resp = client_factory("admin").get("/api/v1/admin/audit-timeline")
    assert resp.status_code == 200, resp.text
    _assert_no_leak(resp.text)
