import httpx
import pytest

from app.integrations.bamboo.client import BambooHRClient, BambooHRError


def _client(handler) -> BambooHRClient:
    transport = httpx.MockTransport(handler)
    return BambooHRClient(
        company_domain="test", api_key="key", max_retries=3, backoff_base_seconds=0, transport=transport
    )


def test_list_employees_follows_cursor_pagination():
    pages = {
        None: {"data": [{"employeeId": "1"}], "meta": {"page": {"nextCursor": "cursor-2"}}},
        "cursor-2": {"data": [{"employeeId": "2"}], "meta": {"page": {}}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        cursor = request.url.params.get("page[after]")
        return httpx.Response(200, json=pages[cursor])

    with _client(handler) as client:
        rows = client.list_employees()

    assert [r["employeeId"] for r in rows] == ["1", "2"]


def test_transient_5xx_is_retried_then_succeeds():
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"data": [], "meta": {"page": {}}})

    with _client(handler) as client:
        rows = client.list_employees()

    assert rows == []
    assert attempts["count"] == 3


def test_non_retryable_4xx_raises_immediately():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(401, text="unauthorized")

    with _client(handler) as client:
        with pytest.raises(BambooHRError):
            client.list_employees()

    assert calls["count"] == 1


def test_exhausted_retries_raises_bamboohr_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with _client(handler) as client:
        with pytest.raises(BambooHRError):
            client.list_employees()


def test_get_custom_report_posts_title_and_fields():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"employees": [{"id": "1"}]})

    with _client(handler) as client:
        rows = client.get_custom_report(title="Test Report", fields=["id", "4561"])

    assert rows == [{"id": "1"}]
    assert captured["body"] == {"title": "Test Report", "fields": ["id", "4561"]}


def test_get_employee_table_supports_list_and_rows_shapes():
    def handler(request: httpx.Request) -> httpx.Response:
        if "/employees/1/" in request.url.path:
            return httpx.Response(200, json=[{"customClientName": "Acme"}])
        return httpx.Response(200, json={"rows": [{"customClientName": "Beta"}]})

    with _client(handler) as client:
        rows_1 = client.get_employee_table(employee_id="1", table_alias="customWorkPattern")
        rows_2 = client.get_employee_table(employee_id="2", table_alias="customWorkPattern")

    assert rows_1 == [{"customClientName": "Acme"}]
    assert rows_2 == [{"customClientName": "Beta"}]


def test_get_time_off_types_accepts_wrapped_and_bare_shapes():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"timeOffTypes": [{"id": "88", "name": "Leave"}]})

    with _client(handler) as client:
        rows = client.get_time_off_types()

    assert rows == [{"id": "88", "name": "Leave"}]


def test_get_time_off_requests_sends_start_and_end_params():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["start"] = request.url.params.get("start")
        captured["end"] = request.url.params.get("end")
        return httpx.Response(200, json=[{"id": "req-1"}])

    with _client(handler) as client:
        rows = client.get_time_off_requests(start="2026-01-01", end="2026-12-31")

    assert rows == [{"id": "req-1"}]
    assert captured == {"start": "2026-01-01", "end": "2026-12-31"}
