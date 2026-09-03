import logging

from fastapi.testclient import TestClient

from app.main import app

# raise_server_exceptions=False: the default TestClient re-raises whatever
# the app raised instead of letting the app's own exception handling run,
# which would defeat the point of this test (we're verifying our handler,
# not pytest's).
client = TestClient(app, raise_server_exceptions=False)


def test_unhandled_exception_still_carries_cors_headers(caplog):
    """
    Confirmed live against Azure SQL: a genuine backend bug (an unhandled
    exception with no more specific handler) produced a 500 with no
    Access-Control-Allow-Origin header, because it unwound past
    CORSMiddleware before Starlette's default error response was built.
    The browser reported this as "blocked by CORS policy", completely
    hiding the real 500 - see app/main.py's unhandled_exception_handler.
    """

    @app.get("/__test_unhandled_exception__")
    def _boom():
        raise RuntimeError("boom - simulated unhandled backend bug")

    try:
        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = client.get(
                "/__test_unhandled_exception__",
                headers={"Origin": "http://localhost:3000"},
            )
    finally:
        test_path = "/__test_unhandled_exception__"
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != test_path]

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "boom - simulated unhandled backend bug" not in response.text

    assert len(caplog.records) == 1
    assert caplog.records[0].exc_info is not None


def test_transient_azure_sql_error_surfaces_as_an_informative_503(caplog):
    """
    A confirmed-transient Azure SQL serverless auto-pause/resume signature
    (app/services/sync/db_retry.py's TRANSIENT_SQL_ERROR_CODES/SQLSTATES)
    surfacing mid-request - after the connection was already checked out,
    so the do_connect-level retry never saw it - must return an
    informative 503 the caller can safely retry, never the same generic
    500 a real backend bug gets (which would look identical and hide the
    fact that simply retrying would work).
    """

    @app.get("/__test_transient_db_error__")
    def _boom_transient():
        raise RuntimeError(
            "(pyodbc.OperationalError) ('08001', '[08001] [Microsoft][ODBC Driver 18 for "
            "SQL Server]TCP Provider: Error code 0x2746 (10054) Database is not currently "
            "available. Please retry the connection later. Error 40613')"
        )

    try:
        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = client.get(
                "/__test_transient_db_error__",
                headers={"Origin": "http://localhost:3000"},
            )
    finally:
        test_path = "/__test_transient_db_error__"
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != test_path]

    assert response.status_code == 503
    assert response.headers.get("retry-after") == "5"
    body = response.json()
    assert body["detail"]["error_code"] == "database_resuming"
    assert "try again" in body["detail"]["message"].lower()
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "0x2746" not in response.text  # raw driver error text never reaches the client

    assert len(caplog.records) == 1
    assert caplog.records[0].exc_info is not None


def test_a_non_transient_error_still_gets_the_generic_500(caplog):
    """
    Only the confirmed-transient allowlist gets the 503 treatment -
    every other exception (a real bug, an auth failure, a constraint
    violation) must keep getting the plain, generic 500 unchanged.
    """

    @app.get("/__test_ordinary_bug__")
    def _boom_ordinary():
        raise RuntimeError("KeyError-shaped ordinary programming bug, unrelated to the database")

    try:
        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = client.get("/__test_ordinary_bug__")
    finally:
        test_path = "/__test_ordinary_bug__"
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != test_path]

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
