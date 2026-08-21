import logging

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_live():
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_ready():
    response = client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"] == "ok"


def test_health_ready_reports_unavailable_without_leaking_details(monkeypatch):
    from app import main as main_module

    class _BoomSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("Login failed for user 'super-secret-token-abc123'")

    def _boom_get_db():
        yield _BoomSession()

    app.dependency_overrides[main_module.get_db] = _boom_get_db
    try:
        response = client.get("/health/ready")
    finally:
        app.dependency_overrides.pop(main_module.get_db, None)

    assert response.status_code == 503
    body = response.json()
    assert body == {"status": "unavailable", "checks": {"database": "unavailable"}}
    assert "super-secret-token-abc123" not in response.text


def test_health_ready_logs_the_swallowed_exception_server_side(monkeypatch, caplog):
    """
    The client response deliberately hides the real DB error (see the test
    above), but that means it must survive somewhere - the server log - or
    a real failure becomes undiagnosable. Confirms logger.exception is
    actually called with the underlying exception (not just a generic
    message) and that the request's correlation ID rides along with it.
    """
    from app import main as main_module

    class _BoomSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("Login failed for user 'super-secret-token-abc123'")

    def _boom_get_db():
        yield _BoomSession()

    app.dependency_overrides[main_module.get_db] = _boom_get_db
    try:
        with caplog.at_level(logging.ERROR, logger="app.main"):
            response = client.get("/health/ready", headers={"X-Correlation-Id": "test-correlation-id"})
    finally:
        app.dependency_overrides.pop(main_module.get_db, None)

    assert response.status_code == 503
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.exc_info is not None
    assert "super-secret-token-abc123" in str(record.exc_info[1])
    assert record.correlation_id == "test-correlation-id"
