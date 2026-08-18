"""
End-to-end proof (real get_current_user dependency, not overridden) that
the X-Dev-User-Email header only authenticates when the server's own
settings report environment="dev" — never in test/uat/prod, regardless of
what the client sends.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.db import Base, get_db
from app.main import app
from app.models import User


@pytest.fixture()
def seeded_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False)
    db = session_local()
    admin = User(email="admin@example.com", email_normalized="admin@example.com", is_portal_admin=True)
    db.add(admin)
    db.commit()
    yield db
    db.close()
    engine.dispose()


def _settings_for(environment: str) -> Settings:
    if environment in ("uat", "prod"):
        return Settings(
            environment=environment,
            database_url="mssql+pyodbc://user:pass@server/db",
            entra_tenant_id="11111111-1111-1111-1111-111111111111",
            entra_api_audience="api://diji-customer-portal",
            entra_allowed_issuers="https://login.microsoftonline.com/11111111-1111-1111-1111-111111111111/v2.0",
        )
    return Settings(environment=environment, database_url="sqlite:///:memory:")


def _client_for_environment(seeded_db, environment: str) -> TestClient:
    app.dependency_overrides[get_db] = lambda: seeded_db
    app.dependency_overrides[get_settings] = lambda: _settings_for(environment)
    return TestClient(app)


def test_dev_header_authenticates_in_dev_environment(seeded_db):
    client = _client_for_environment(seeded_db, "dev")
    try:
        response = client.get("/api/v1/me", headers={"X-Dev-User-Email": "admin@example.com"})
        assert response.status_code == 200
        assert response.json()["email"] == "admin@example.com"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("environment", ["test", "uat", "prod"])
def test_dev_header_is_ignored_outside_dev_environment(seeded_db, environment):
    client = _client_for_environment(seeded_db, environment)
    try:
        response = client.get("/api/v1/me", headers={"X-Dev-User-Email": "admin@example.com"})
        # Falls through to real Entra validation, which fails (no bearer token) -> 401.
        assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_dev_identities_endpoint_404s_outside_dev(seeded_db):
    client = _client_for_environment(seeded_db, "prod")
    try:
        response = client.get("/api/v1/dev/identities")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_dev_identities_endpoint_lists_seeded_users_in_dev(seeded_db):
    client = _client_for_environment(seeded_db, "dev")
    try:
        response = client.get("/api/v1/dev/identities")
        assert response.status_code == 200
        emails = {row["email"] for row in response.json()}
        assert "admin@example.com" in emails
    finally:
        app.dependency_overrides.clear()


def test_public_config_reports_dev_auth_flag_truthfully(seeded_db):
    dev_client = _client_for_environment(seeded_db, "dev")
    try:
        assert dev_client.get("/api/v1/config").json()["dev_auth_enabled"] is True
    finally:
        app.dependency_overrides.clear()

    prod_client = _client_for_environment(seeded_db, "prod")
    try:
        assert prod_client.get("/api/v1/config").json()["dev_auth_enabled"] is False
    finally:
        app.dependency_overrides.clear()
