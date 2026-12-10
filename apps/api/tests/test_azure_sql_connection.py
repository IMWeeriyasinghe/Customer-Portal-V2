"""
Managed-identity Azure SQL connection wiring (app/core/db.py). No real
Azure SQL connection is made anywhere here - azure.identity's
DefaultAzureCredential is monkeypatched with a fake that hands back a
counted, fixed-value token, so these tests only prove:

  1. the do_connect token listener is attached when (and only when) the
     configured DATABASE_URL is a mssql dialect;
  2. the token is fetched fresh per new physical connection (not cached
     once at process/engine-build time) - proven by simulating more than
     one "new connection" do_connect event and asserting get_token was
     called more than once;
  3. no password/uid ever appears anywhere in the connection parameters
     the token listener produces.
"""
import sys
import types
from unittest.mock import MagicMock

from sqlalchemy import create_engine

from app.core.db import _SQL_COPT_SS_ACCESS_TOKEN, _attach_azure_sql_token_listener, _is_mssql_url


class _FakeToken:
    def __init__(self, value: str) -> None:
        self.token = value


class _FakeCredential:
    """Stands in for azure.identity.DefaultAzureCredential. Counts calls so
    tests can prove get_token is invoked per-connect, not once."""

    def __init__(self) -> None:
        self.call_count = 0

    def get_token(self, *scopes: str):
        self.call_count += 1
        return _FakeToken(f"fake-access-token-{self.call_count}")


def _fire_do_connect(engine) -> dict:
    """
    Directly invokes every registered "do_connect" handler with a fresh
    cparams dict, the same way SQLAlchemy's connection pool would when
    opening one new physical DBAPI connection - without actually calling
    a real DBAPI connect() (which would reject the mssql-only
    attrs_before kwarg on a stand-in sqlite engine). do_connect handlers
    are dispatched off the dialect, not the engine itself.
    """
    cparams: dict = {}
    for fn in engine.dialect.dispatch.do_connect:
        fn(engine.dialect, None, [], cparams)
    return cparams


def test_is_mssql_url_detects_the_mssql_dialect_only():
    assert _is_mssql_url("mssql+pyodbc://@server/db?driver=ODBC+Driver+18+for+SQL+Server") is True
    assert _is_mssql_url("sqlite:///./dev.db") is False


def test_do_connect_listener_is_attached_for_a_mssql_engine(monkeypatch):
    fake_credential = _FakeCredential()
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", lambda: fake_credential)

    # SQLite engine used only as a stand-in Engine object to attach the
    # listener to (attaching a listener doesn't require a live mssql
    # server) - what's under test is that _attach_azure_sql_token_listener
    # registers a "do_connect" handler at all.
    engine = create_engine("sqlite:///:memory:")
    _attach_azure_sql_token_listener(engine)

    cparams = _fire_do_connect(engine)

    assert fake_credential.call_count == 1
    assert _SQL_COPT_SS_ACCESS_TOKEN in cparams["attrs_before"]


def test_token_is_refetched_on_every_new_physical_connection(monkeypatch):
    """Proves the listener does NOT cache a token itself - each simulated
    new-connection do_connect event must call get_token again."""
    fake_credential = _FakeCredential()
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", lambda: fake_credential)

    engine = create_engine("sqlite:///:memory:")
    _attach_azure_sql_token_listener(engine)

    # Each call simulates one new physical connection being opened (a pool
    # checkout after dispose(), a reconnect after a dropped connection,
    # etc). A process-lifetime-cached token would only call get_token once
    # no matter how many times this loop ran - asserting call_count == 3
    # is exactly what would fail under that (wrong) design.
    for _ in range(3):
        _fire_do_connect(engine)

    assert fake_credential.call_count == 3


def test_token_listener_never_sets_uid_or_password(monkeypatch):
    fake_credential = _FakeCredential()
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", lambda: fake_credential)

    engine = create_engine("sqlite:///:memory:")
    _attach_azure_sql_token_listener(engine)

    cparams = _fire_do_connect(engine)

    serialized = repr(cparams)
    assert "uid" not in cparams
    assert "pwd" not in cparams
    assert "password" not in serialized.lower()


def test_make_engine_attaches_listener_only_for_mssql_url(monkeypatch):
    """app.core.db._make_engine() should only wire the token listener for a
    mssql DATABASE_URL, leaving the sqlite path completely untouched."""
    import app.core.db as db_module

    attach_calls = []
    monkeypatch.setattr(db_module, "_attach_azure_sql_token_listener", lambda engine: attach_calls.append(engine))

    class _FakeSettings:
        database_url = "sqlite:///:memory:"

    monkeypatch.setattr(db_module, "get_settings", lambda: _FakeSettings())
    db_module._make_engine()
    assert attach_calls == []

    class _FakeMssqlSettings:
        database_url = "mssql+pyodbc://@server/db?driver=ODBC+Driver+18+for+SQL+Server"

    monkeypatch.setattr(db_module, "get_settings", lambda: _FakeMssqlSettings())
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", MagicMock())
    # Building an mssql+pyodbc engine imports pyodbc, which requirements.txt
    # deliberately skips on macOS (no ODBC driver there). A stand-in module
    # keeps this test platform-independent; no connection is ever opened.
    fake_pyodbc = types.ModuleType("pyodbc")
    fake_pyodbc.version = "5.1.0"
    fake_pyodbc.paramstyle = "qmark"
    fake_pyodbc.Cursor = type("Cursor", (), {"nextset": None})
    monkeypatch.setitem(sys.modules, "pyodbc", sys.modules.get("pyodbc", fake_pyodbc))
    db_module._make_engine()
    assert len(attach_calls) == 1
