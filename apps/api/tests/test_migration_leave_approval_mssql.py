"""
v2.28.0: migration ad3e4f5a6b72 must create a FILTERED unique index for the
active leave decision on SQL Server. A plain unique index there allows only
one NULL active_key, so a second completed decision would fail to insert.

No SQL Server is available locally, so the DDL is rendered offline with the
mssql dialect (the guarded table/column checks are stubbed to "absent").
Whether Azure SQL accepts it is verified only by the authorised DEV run.
"""
import importlib.util
import io
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

_VERSIONS = Path(__file__).resolve().parents[3] / "database" / "migrations" / "versions"


def _render(dialect: str) -> str:
    path = next(_VERSIONS.glob("ad3e4f5a6b72_*.py"))
    spec = importlib.util.spec_from_file_location("mig_ad3e4f5a6b72", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module._cols = lambda table: set()
    module._has = lambda table: False

    buf = io.StringIO()
    ctx = MigrationContext.configure(dialect_name=dialect, opts={"as_sql": True, "output_buffer": buf})
    with Operations.context(ctx):
        module.upgrade()
    return buf.getvalue()


def test_sql_server_gets_a_filtered_unique_active_key_index():
    ddl = _render("mssql")
    assert (
        "CREATE UNIQUE INDEX ix_leave_approval_decisions_active_key ON leave_approval_decisions "
        "(active_key) WHERE active_key IS NOT NULL"
    ) in ddl
    assert (
        "CONSTRAINT uq_leave_notif_req_rcpt_ver UNIQUE "
        "(leave_request_id, recipient_user_id, request_version)"
    ) in ddl
    assert "ALTER TABLE leave_requests ADD request_version VARCHAR(64) NULL" in ddl


def test_sqlite_uses_a_plain_unique_index_which_already_allows_many_nulls():
    ddl = _render("sqlite")
    assert (
        "CREATE UNIQUE INDEX ix_leave_approval_decisions_active_key ON leave_approval_decisions "
        "(active_key)"
    ) in ddl
    assert "WHERE" not in ddl.split("ix_leave_approval_decisions_active_key", 1)[1].split(";", 1)[0]
