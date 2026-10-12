"""
Microsoft Graph directory-read client (2.13.0 Entra directory match).

Auth is the exact same app-only pattern already proven in production by
``app/services/mail/transport.py::GraphMailTransport`` - a token from
``DefaultAzureCredential`` (on Azure App Service this resolves to the API's
system-assigned managed identity; no client secret, no certificate, no
stored bearer token). This client requests the Graph application
permission ``User.Read.All`` instead of ``Mail.Send``, but the credential
mechanism, scope shape (``https://graph.microsoft.com/.default``), and
"never log the token" rule are identical - deliberately not re-architected.

Retry/backoff shape is adapted from
``app/integrations/bamboo/client.py::BambooHRClient._request_with_retry``
(bounded retry + exponential backoff on transport errors and
429/5xx), since ``GraphMailTransport`` itself has no retry at all and
``app/services/sync/db_retry.py`` is SQL-specific. A 401/403 is NEVER
retried - it is raised immediately as ``GraphPermissionError`` so a caller
can distinguish "permission not yet consented" from "transient failure"
instead of exhausting retries against a wall.

``list_users()`` returns the full response, fully paginated, before the
caller touches the local cache - a mid-sync Graph failure must never leave
a partially-overwritten ``entra_directory`` table (see
app/services/entra_directory.py::sync_entra_directory).
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

_USER_SELECT_FIELDS = "id,displayName,userPrincipalName,mail,otherMails,userType,externalUserState,createdDateTime"


class GraphDirectoryError(Exception):
    """A directory read failed after exhausting retries, or hit a non-retryable error."""


class GraphPermissionError(GraphDirectoryError):
    """
    Graph returned 401/403 - the managed identity's User.Read.All
    application permission is missing or not yet admin-consented. Never
    retried (retrying a permission error wastes the whole backoff budget
    on something that will not change within one sync attempt).
    """


class GraphDirectoryClient:
    _GRAPH_SCOPE = "https://graph.microsoft.com/.default"
    _TIMEOUT_SECONDS = 30.0

    def __init__(
        self,
        *,
        base_url: str = "https://graph.microsoft.com/v1.0",
        page_size: int = 999,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        token_provider: Callable[[], str] | None = None,
        http_get: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._base_url = base_url
        self._page_size = page_size
        self._max_retries = max_retries
        self._backoff_base = backoff_base_seconds
        self._token_provider = token_provider
        self._http_get = http_get
        self._sleep = sleep

    def _acquire_token(self) -> str:
        if self._token_provider is not None:
            return self._token_provider()
        from azure.identity import DefaultAzureCredential

        credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
        return credential.get_token(self._GRAPH_SCOPE).token

    def _get(self, url: str, *, headers: dict[str, str]) -> httpx.Response:
        if self._http_get is not None:
            return self._http_get(url, headers=headers)
        return httpx.get(url, headers=headers, timeout=self._TIMEOUT_SECONDS)

    def _request_with_retry(self, url: str, *, token: str) -> dict:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                response = self._get(url, headers=headers)
            except httpx.TransportError as exc:
                last_error = exc
                if attempt < self._max_retries:
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue

            status_code = getattr(response, "status_code", 0)
            if status_code in (401, 403):
                # Never retried - see GraphPermissionError's docstring.
                raise GraphPermissionError(
                    f"GET {url} returned {status_code} - User.Read.All is missing or not "
                    "admin-consented for this managed identity."
                )
            if status_code == 429 or status_code >= 500:
                last_error = GraphDirectoryError(f"GET {url} returned {status_code}")
                if attempt < self._max_retries:
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue
            if status_code >= 400:
                raise GraphDirectoryError(
                    f"GET {url} failed with a non-retryable status {status_code}: {response.text[:500]}"
                )
            return response.json()

        raise GraphDirectoryError(f"GET {url} failed after {self._max_retries} attempts: {last_error}")

    def list_users(self) -> list[dict]:
        """
        Fully paginated ``GET /users``, following ``@odata.nextLink`` until
        exhausted. Raises ``GraphDirectoryError``/``GraphPermissionError``
        rather than returning a partial list on failure - callers must
        never treat a short list as "everyone" (see this client's and
        sync_entra_directory's module docstrings).
        """
        token = self._acquire_token()
        all_users: list[dict] = []
        url = f"{self._base_url}/users?$select={_USER_SELECT_FIELDS}&$top={self._page_size}"
        while url:
            data = self._request_with_retry(url, token=token)
            all_users.extend(data.get("value", []))
            url = data.get("@odata.nextLink") or ""
        return all_users
