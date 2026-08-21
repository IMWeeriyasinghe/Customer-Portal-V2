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
