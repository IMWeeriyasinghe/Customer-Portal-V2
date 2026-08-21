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
