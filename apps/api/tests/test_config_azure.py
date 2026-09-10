"""
Startup configuration validation for Azure deployability
(app/core/config.py Settings.validate_for_environment). No real Azure
connection or Entra token is involved - these just exercise the pydantic
validators with in-memory Settings(...) construction.
"""
import pytest
from pydantic import ValidationError

from app.core.config import AZURE_HOSTED_ENVIRONMENTS, Settings


def _valid_entra_kwargs() -> dict:
    return {
        "entra_tenant_id": "11111111-1111-1111-1111-111111111111",
        "entra_api_audience": "api://22222222-2222-2222-2222-222222222222",
        "entra_allowed_issuers": "https://login.microsoftonline.com/tenant/v2.0",
        # Every Azure-hosted environment must set the one public portal URL
        # invitation emails link to (never derived from headers / CORS).
        "portal_public_url": "https://customerportal-dev.dijitalteam.com",
    }


def test_azure_dev_is_a_recognized_azure_hosted_environment():
    assert "azure-dev" in AZURE_HOSTED_ENVIRONMENTS
    assert "uat" in AZURE_HOSTED_ENVIRONMENTS
    assert "prod" in AZURE_HOSTED_ENVIRONMENTS
    assert "dev" not in AZURE_HOSTED_ENVIRONMENTS
    assert "test" not in AZURE_HOSTED_ENVIRONMENTS


def test_azure_dev_rejects_a_sqlite_database_url():
    with pytest.raises(ValidationError, match="sqlite is not permitted"):
        Settings(environment="azure-dev", database_url="sqlite:///./dev.db", **_valid_entra_kwargs())


def test_azure_dev_accepts_a_mssql_database_url():
    settings = Settings(
        environment="azure-dev",
        database_url="mssql+pyodbc://@server.database.windows.net/db?driver=ODBC+Driver+18+for+SQL+Server",
        **_valid_entra_kwargs(),
    )
    assert settings.environment == "azure-dev"


def test_deployed_env_without_portal_public_url_stays_blank_no_localhost_fallback():
    """A deployed environment that forgets PORTAL_PUBLIC_URL does NOT silently
    fall back to localhost (or ALLOWED_ORIGINS) - it stays "" so the send /
    preview paths fail closed instead of emailing a wrong link."""
    kwargs = _valid_entra_kwargs()
    kwargs.pop("portal_public_url")
    settings = Settings(
        environment="azure-dev",
        database_url="mssql+pyodbc://@s.database.windows.net/db?driver=ODBC+Driver+18+for+SQL+Server",
        **kwargs,
    )
    assert settings.portal_public_url == ""


def test_azure_dev_normalises_a_trailing_slash_on_the_portal_url():
    kwargs = _valid_entra_kwargs()
    kwargs["portal_public_url"] = "https://customerportal-dev.dijitalteam.com/"
    settings = Settings(
        environment="azure-dev",
        database_url="mssql+pyodbc://@s.database.windows.net/db?driver=ODBC+Driver+18+for+SQL+Server",
        **kwargs,
    )
    assert settings.portal_public_url == "https://customerportal-dev.dijitalteam.com"


def test_plain_dev_falls_back_to_localhost_portal_url():
    settings = Settings(environment="dev", database_url="sqlite:///./dev.db")
    assert settings.portal_public_url == "http://localhost:3000"


def test_plain_dev_still_permits_sqlite():
    settings = Settings(environment="dev", database_url="sqlite:///./dev.db")
    assert settings.database_url.startswith("sqlite")


def test_plain_test_still_permits_sqlite():
    settings = Settings(environment="test", database_url="sqlite:///./dev.db")
    assert settings.database_url.startswith("sqlite")


def test_azure_blob_backend_requires_account_name_and_container_name():
    with pytest.raises(ValidationError, match="AZURE_STORAGE_ACCOUNT_NAME"):
        Settings(content_storage_backend="azure")


def test_azure_blob_backend_requires_container_name_even_with_account_name_set():
    with pytest.raises(ValidationError, match="AZURE_STORAGE_CONTAINER_NAME"):
        Settings(content_storage_backend="azure", azure_storage_account_name="stdtnextportaldev")


def test_azure_blob_backend_succeeds_when_fully_configured():
    settings = Settings(
        content_storage_backend="azure",
        azure_storage_account_name="stdtnextportaldev",
        azure_storage_container_name="portal-announcements",
    )
    assert settings.content_storage_backend == "azure"


def test_local_backend_requires_no_azure_storage_settings():
    settings = Settings()
    assert settings.content_storage_backend == "local"
