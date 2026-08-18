"""
Dev-only identity bypass safety tests: proves the bypass only works when
the server's own ENVIRONMENT is literally "dev", never based on any
client-supplied value, and never fabricates a user.
"""
from app.core.config import Settings
from app.core.dev_auth import is_dev_auth_available, resolve_dev_user


def _settings(environment: str) -> Settings:
    if environment in ("uat", "prod"):
        # Fail-closed validation requires full Entra config + a non-sqlite
        # DB for these environments — supply well-formed placeholders since
        # these tests never actually connect to this database_url.
        return Settings(
            environment=environment,
            database_url="mssql+pyodbc://user:pass@server/db",
            entra_tenant_id="11111111-1111-1111-1111-111111111111",
            entra_api_audience="api://diji-customer-portal",
            entra_allowed_issuers="https://login.microsoftonline.com/11111111-1111-1111-1111-111111111111/v2.0",
        )
    return Settings(environment=environment, database_url="sqlite:///:memory:")


def test_dev_auth_only_available_in_dev_environment():
    assert is_dev_auth_available(_settings("dev")) is True
    assert is_dev_auth_available(_settings("test")) is False
    assert is_dev_auth_available(_settings("uat")) is False
    assert is_dev_auth_available(_settings("prod")) is False


def test_resolve_dev_user_returns_none_outside_dev(db_session):
    from app.models import User

    user = User(email="admin@example.com", email_normalized="admin@example.com", is_portal_admin=True)
    db_session.add(user)
    db_session.commit()

    assert resolve_dev_user(db_session, settings=_settings("uat"), email="admin@example.com") is None
    assert resolve_dev_user(db_session, settings=_settings("prod"), email="admin@example.com") is None


def test_resolve_dev_user_finds_seeded_user_in_dev(db_session):
    from app.models import User

    user = User(email="admin@example.com", email_normalized="admin@example.com", is_portal_admin=True)
    db_session.add(user)
    db_session.commit()

    found = resolve_dev_user(db_session, settings=_settings("dev"), email="ADMIN@EXAMPLE.COM")
    assert found is not None
    assert found.id == user.id


def test_resolve_dev_user_never_fabricates_an_account(db_session):
    result = resolve_dev_user(db_session, settings=_settings("dev"), email="nobody@example.com")
    assert result is None
