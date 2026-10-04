"""
GET /api/v1/version - unauthenticated, safe build/version metadata (docs:
deployment versioning). Never exposes a secret; used by the UI footer and
by environment-parity checks (app_version + git_sha + migration head).
"""
from fastapi.testclient import TestClient

from app.main import app


def test_version_is_unauthenticated_and_returns_200():
    client = TestClient(app)
    resp = client.get("/api/v1/version")
    assert resp.status_code == 200


def test_version_shape_and_defaults():
    client = TestClient(app)
    body = client.get("/api/v1/version").json()
    assert body["application"] == "Customer Portal V2"
    # VERSION file is the default source - never invented per environment.
    assert body["version"]
    assert isinstance(body["git_sha"], str)
    assert isinstance(body["build_id"], str)
    assert isinstance(body["build_time"], str)
    # v2.11.1: release_date is always present as a string field (possibly
    # empty on a plain local/CI run with no RELEASE_DATE env var) - never
    # absent from the payload shape, so the frontend footer can rely on
    # the key existing.
    assert isinstance(body["release_date"], str)
    assert body["environment"]
    # Test env uses a SQLite DB with no alembic_version table populated by
    # this test run, so migration may legitimately be None - the endpoint
    # must not 500 either way.
    assert body["migration"] is None or isinstance(body["migration"], str)


def test_version_never_exposes_a_connection_string_or_secret():
    client = TestClient(app)
    body = client.get("/api/v1/version")
    text = body.text.lower()
    for forbidden in ("password", "pwd=", "database_url", "secret", "connectionstring"):
        assert forbidden not in text


def test_version_reflects_env_overrides(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("APP_VERSION", "9.9.9")
    monkeypatch.setenv("GIT_SHA", "deadbeef1234")
    monkeypatch.setenv("BUILD_ID", "42")
    monkeypatch.setenv("BUILD_TIME", "2026-09-03T00:00:00Z")
    monkeypatch.setenv("RELEASE_DATE", "2026-10-04")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        body = client.get("/api/v1/version").json()
        assert body["version"] == "9.9.9"
        assert body["git_sha"] == "deadbeef1234"
        assert body["build_id"] == "42"
        assert body["build_time"] == "2026-09-03T00:00:00Z"
        assert body["release_date"] == "2026-10-04"
    finally:
        get_settings.cache_clear()


def test_version_migration_reflects_the_connected_database():
    """
    Against a DB that genuinely has an alembic_version row, the endpoint
    reports it - proving the DB-backed parity signal actually works, not
    just that the field exists. Uses its own throwaway in-memory SQLite
    engine (never the app's real dev.db) via a dependency override.
    """
    import uuid

    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core.db import get_db as real_get_db

    # StaticPool: a single shared connection, so the setup writes above and
    # the request's own read see the same in-memory database (a plain
    # sqlite:///:memory: engine hands out a fresh, empty DB per connection).
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(bind=engine)
    db = Session()
    version_num = f"test{uuid.uuid4().hex[:8]}"
    db.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
    db.execute(text("INSERT INTO alembic_version (version_num) VALUES (:v)"), {"v": version_num})
    db.commit()

    def _override():
        yield db

    app.dependency_overrides[real_get_db] = _override
    try:
        client = TestClient(app)
        body = client.get("/api/v1/version").json()
        assert body["migration"] == version_num
    finally:
        app.dependency_overrides.pop(real_get_db, None)
        db.close()
        engine.dispose()
