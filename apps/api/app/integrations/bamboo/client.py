"""
BambooHR HTTP client (FLOW.md §7 "selectively port and test"): HTTP Basic
auth (API key as username), cursor pagination for /employees, the
/employees/directory and /reports/custom endpoints, and bounded
retry/backoff for transient failures. Re-implemented against httpx rather
than copied from the legacy `requests`-based client, but preserves the
same proven endpoint shapes and pagination contract.

Never logs the API key. Never fails open: a request that exhausts its
retries raises BambooHRError, which callers must treat as "could not
determine current state" — never as "no employees/no clients" (FLOW.md
§10: a Client Details fetch failure must not close assignments).
"""
import time
from typing import Any

import httpx


class BambooHRError(Exception):
    pass


def sanitize_bamboo_error(text: str, *, api_key: str) -> str:
    """Scrubs the configured API key out of error text before it reaches a log line, audit event, or response."""
    if api_key and api_key in text:
        text = text.replace(api_key, "[REDACTED]")
    return text


class BambooHRClient:
    def __init__(
        self,
        *,
        company_domain: str,
        api_key: str,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._base_url = f"https://{company_domain}.bamboohr.com/api/v1"
        self._auth = httpx.BasicAuth(api_key, "x")
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff_base = backoff_base_seconds
        self._client = httpx.Client(
            auth=self._auth,
            timeout=timeout_seconds,
            transport=transport,
            headers={"Accept": "application/json"},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "BambooHRClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _request_with_retry(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                response = self._client.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                last_error = exc
                if attempt < self._max_retries:
                    time.sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue

            if response.status_code == 429 or response.status_code >= 500:
                last_error = BambooHRError(f"{method} {url} returned {response.status_code}")
                if attempt < self._max_retries:
                    time.sleep(self._backoff_base * (2 ** (attempt - 1)))
                continue

            if response.status_code >= 400:
                raise BambooHRError(
                    f"{method} {url} failed with a non-retryable status {response.status_code}: "
                    f"{response.text[:500]}"
                )

            return response

        raise BambooHRError(f"{method} {url} failed after {self._max_retries} attempts: {last_error}")

    def list_employees(self, *, page_limit: int = 100) -> list[dict]:
        """Trusted active-employee/status source: GET /employees, cursor-paginated."""
        all_rows: list[dict] = []
        url = f"{self._base_url}/employees"
        params: dict[str, Any] | None = {"page[limit]": page_limit}

        while True:
            response = self._request_with_retry("GET", url, params=params)
            data = response.json()
            all_rows.extend(data.get("data", []))

            next_cursor = self._extract_next_cursor(data)
            if not next_cursor:
                break

            if str(next_cursor).startswith("http"):
                url, params = next_cursor, None
            else:
                url = f"{self._base_url}/employees"
                params = {"page[limit]": page_limit, "page[after]": next_cursor}

        return all_rows

    @staticmethod
    def _extract_next_cursor(data: dict) -> str | None:
        meta = data.get("meta")
        if isinstance(meta, dict):
            page = meta.get("page")
            if isinstance(page, dict):
                for key in ("nextCursor", "next", "after"):
                    if page.get(key):
                        return page[key]
        links = data.get("_links") or data.get("links")
        if isinstance(links, dict) and links.get("next"):
            next_link = links["next"]
            if isinstance(next_link, dict):
                return next_link.get("href") or next_link.get("url")
            return next_link
        return None

    def get_directory(self) -> list[dict]:
        """Supporting fields (displayName, supervisor, photo): GET /employees/directory."""
        response = self._request_with_retry("GET", f"{self._base_url}/employees/directory")
        return response.json().get("employees", [])

    def get_custom_report(self, *, title: str, fields: list[str]) -> list[dict]:
        """POST /reports/custom — the primary source for most employee/leave detail fields."""
        response = self._request_with_retry(
            "POST",
            f"{self._base_url}/reports/custom",
            params={"format": "JSON"},
            json={"title": title, "fields": fields},
        )
        return response.json().get("employees", [])

    def get_employee_table(self, *, employee_id: str, table_alias: str) -> list[dict]:
        """Per-employee table read, e.g. Client Details: GET /employees/{id}/tables/{table_alias}."""
        response = self._request_with_retry(
            "GET", f"{self._base_url}/employees/{employee_id}/tables/{table_alias}"
        )
        data = response.json()
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            return data["rows"]
        return []

    def get_employee_fields(self, *, employee_id: str, fields: list[str]) -> dict:
        """
        Single-employee read: GET /employees/{id}?fields=... — the only
        endpoint that returns a stable numeric supervisor id
        (`supervisorEId`); the bulk directory/jobInfo endpoints only ever
        return the supervisor's display name as free text (confirmed
        against the legacy sync's own live investigation - see
        docs/integrations/bamboohr/BAMBOO_MAPPING.md's Reports To / Diji BP section). Used one
        employee at a time, same cost class as get_employee_table().
        """
        response = self._request_with_retry(
            "GET", f"{self._base_url}/employees/{employee_id}", params={"fields": ",".join(fields)}
        )
        data = response.json()
        return data if isinstance(data, dict) else {}

    def get_time_off_types(self) -> list[dict]:
        """GET /meta/time_off/types — tolerant of the several wrapper-key shapes BambooHR tenants return."""
        response = self._request_with_retry("GET", f"{self._base_url}/meta/time_off/types")
        return self._extract_list(
            response.json(), keys=("timeOffTypes", "timeOffType", "types", "data", "items", "value")
        )

    def get_time_off_requests(self, *, start: str, end: str) -> list[dict]:
        """GET /time_off/requests?start=&end= — no pagination; a single call covers the whole range."""
        response = self._request_with_retry(
            "GET", f"{self._base_url}/time_off/requests", params={"start": start, "end": end}
        )
        return self._extract_list(
            response.json(), keys=("timeOffRequests", "timeOffRequest", "requests", "data", "value", "items")
        )

    @staticmethod
    def _extract_list(data: Any, *, keys: tuple[str, ...]) -> list[dict]:
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in keys:
                if isinstance(data.get(key), list):
                    return data[key]
        return []
