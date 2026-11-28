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
_SEARCH_SELECT_FIELDS = "id,displayName,userPrincipalName,mail,jobTitle,department"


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

    def _request_with_retry(
        self, url: str, *, token: str, extra_headers: dict[str, str] | None = None
    ) -> dict:
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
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

    def search_users(self, query: str, *, limit: int = 15) -> list[dict]:
        """
        Search directory users by display name or email using ``$filter``
        with ``startswith``. Returns up to ``limit`` results. Uses
        ``User.Read.All`` (already consented for the full sync).

        Falls back to ``$search`` with ``ConsistencyLevel: eventual`` if
        the ``$filter`` approach returns nothing — ``$search`` supports
        substring matching but requires the advanced query header.
        """
        if not query or not query.strip():
            return []
        token = self._acquire_token()
        q = query.strip().replace("'", "''")
        # Graph requires ConsistencyLevel: eventual + $count=true for $filter with
        # startswith() across multiple properties (OR conditions). Without these headers
        # Graph returns 400 "Request_UnsupportedQuery".
        _eventual = {"ConsistencyLevel": "eventual"}
        filter_url = (
            f"{self._base_url}/users?"
            f"$select={_SEARCH_SELECT_FIELDS}"
            f"&$top={limit}"
            f"&$count=true"
            f"&$filter=startswith(displayName,'{q}')"
            f" or startswith(mail,'{q}') or startswith(userPrincipalName,'{q}')"
        )
        data = self._request_with_retry(filter_url, token=token, extra_headers=_eventual)
        results = data.get("value", [])
        if results:
            return results[:limit]
        # Fallback: $search supports substring matching (not just startswith).
        search_url = (
            f"{self._base_url}/users?"
            f"$select={_SEARCH_SELECT_FIELDS}"
            f"&$top={limit}"
            f"&$count=true"
            f"&$search=\"displayName:{q}\" OR \"mail:{q}\""
        )
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "ConsistencyLevel": "eventual",
        }
        for attempt in range(1, self._max_retries + 1):
            try:
                response = self._get(search_url, headers=headers)
            except Exception:  # noqa: BLE001
                if attempt < self._max_retries:
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue
            status_code = getattr(response, "status_code", 0)
            if status_code in (401, 403):
                raise GraphPermissionError(f"search GET returned {status_code}")
            if status_code == 429 or status_code >= 500:
                if attempt < self._max_retries:
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue
            if status_code >= 400:
                return []
            return (response.json().get("value", []))[:limit]
        return []

    def get_user_photo(self, object_id: str) -> bytes | None:
        """Return raw JPEG bytes for a user's profile photo, or None."""
        token = self._acquire_token()
        url = f"{self._base_url}/users/{object_id}/photos/48x48/$value"
        headers = {"Authorization": f"Bearer {token}"}
        try:
            if self._http_get is not None:
                response = self._http_get(url, headers=headers)
            else:
                import httpx as _httpx
                response = _httpx.get(url, headers=headers, timeout=self._TIMEOUT_SECONDS)
            if getattr(response, "status_code", 0) == 200:
                return response.content
        except Exception:  # noqa: BLE001
            pass
        return None

    def search_groups(self, query: str, *, limit: int = 15) -> list[dict]:
        """Search mail-enabled groups by display name or email.

        Requires ``Group.Read.All`` application permission on the managed
        identity.  Returns up to ``limit`` results.  Each result dict
        includes at minimum:
          id, displayName, mail, groupTypes, mailEnabled, securityEnabled.

        Raises ``GraphPermissionError`` on 401/403 (permission not consented).
        Returns ``[]`` on other non-fatal errors.
        """
        if not query or not query.strip():
            return []
        token = self._acquire_token()
        q = query.strip().replace("'", "''")
        _GROUP_SELECT = "id,displayName,mail,groupTypes,mailEnabled,securityEnabled,description"
        # ConsistencyLevel: eventual + $count=true required for $filter with startswith()
        # on group properties — same constraint as user search.
        _eventual = {"ConsistencyLevel": "eventual"}
        filter_url = (
            f"{self._base_url}/groups?"
            f"$select={_GROUP_SELECT}"
            f"&$top={limit}"
            f"&$count=true"
            f"&$filter=mailEnabled eq true"
            f" and (startswith(displayName,'{q}') or startswith(mail,'{q}'))"
        )
        try:
            data = self._request_with_retry(filter_url, token=token, extra_headers=_eventual)
            results = data.get("value", [])
        except GraphPermissionError:
            raise
        except Exception:  # noqa: BLE001
            results = []
        if results:
            return results[:limit]
        # Fallback: $search with eventual consistency for substring matching.
        search_url = (
            f"{self._base_url}/groups?"
            f"$select={_GROUP_SELECT}"
            f"&$top={limit}"
            f"&$count=true"
            f"&$filter=mailEnabled eq true"
            f"&$search=\"displayName:{q}\" OR \"mail:{q}\""
        )
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "ConsistencyLevel": "eventual",
        }
        for attempt in range(1, self._max_retries + 1):
            try:
                response = self._get(search_url, headers=headers)
            except Exception:  # noqa: BLE001
                if attempt < self._max_retries:
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue
            status_code = getattr(response, "status_code", 0)
            if status_code in (401, 403):
                raise GraphPermissionError(f"group search returned {status_code}")
            if status_code == 429 or status_code >= 500:
                if attempt < self._max_retries:
                    self._sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue
            if status_code >= 400:
                return []
            return (response.json().get("value", []))[:limit]
        return []
