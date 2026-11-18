"""
Regression guard (v2.17.1): SQLAlchemy renders `column.is_(True)` as
`column IS 1` on the mssql dialect - invalid T-SQL ("Incorrect syntax near
'1'"), while SQLite accepts it. v2.16.0 shipped two such filters, so
/admin/client-documents/clients and every Client Services eligibility check
(/me included, for any user with a client relationship) returned 500 on
Azure SQL although the whole SQLite suite passed. Boolean columns must be
compared with `== true()` / `== false()` (the codebase's established idiom).
"""

import re
import uuid
from pathlib import Path

from sqlalchemy.dialects import mssql

from app.models.client import Client

APP_DIR = Path(__file__).resolve().parents[1] / "app"
_BOOL_IS = re.compile(r"\.(is_|isnot|is_not)\(\s*(True|False)\s*\)")


def test_no_is_true_false_boolean_filters_in_app_code():
    offenders = [
        f"{path.relative_to(APP_DIR.parent)}:{n}: {line.strip()}"
        for path in sorted(APP_DIR.rglob("*.py"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if _BOOL_IS.search(line) and not line.lstrip().startswith("#")
    ]
    assert offenders == [], "use `== true()` / `== false()` instead:\n" + "\n".join(offenders)


class _RecordingQuery:
    """Stands in for Session.query(): records filter criteria, returns no rows."""

    def __init__(self, sink: list):
        self._sink = sink

    def filter(self, *criteria):
        self._sink.extend(criteria)
        return self

    def order_by(self, *_):
        return self

    def all(self):
        return []


class _RecordingSession:
    def __init__(self):
        self.criteria: list = []

    def query(self, *_):
        return _RecordingQuery(self.criteria)


def _mssql_sql(criteria) -> str:
    return " AND ".join(
        str(c.compile(dialect=mssql.dialect(), compile_kwargs={"literal_binds": True})) for c in criteria
    )


def _assert_valid_boolean_tsql(sql: str) -> None:
    assert " IS 1" not in sql and " IS 0" not in sql, sql
    assert "clients.is_active = 1" in sql, sql
    assert "clients.is_internal_bench = 0" in sql, sql
    assert "clients.classification = 'external'" in sql, sql


def test_client_services_eligibility_query_compiles_to_valid_tsql():
    from app.services.client_services import _eligible_external_client_ids

    db = _RecordingSession()
    assert _eligible_external_client_ids(db, [uuid.uuid4()]) == set()
    _assert_valid_boolean_tsql(_mssql_sql(db.criteria))


def test_document_client_picker_query_compiles_to_valid_tsql():
    from app.api.v1.client_documents import admin_list_document_clients
    from app.core.config import Settings

    db = _RecordingSession()
    settings = Settings.model_construct(client_documents_enabled=True)
    assert admin_list_document_clients(admin=None, db=db, settings=settings) == []
    _assert_valid_boolean_tsql(_mssql_sql(db.criteria))


def test_guard_regex_catches_the_original_bug():
    assert _BOOL_IS.search("Client.is_active.is_(True),")
    assert not _BOOL_IS.search("Client.is_active == true(),")
    assert str(Client.is_active.is_(True).compile(dialect=mssql.dialect())).endswith("IS 1")
