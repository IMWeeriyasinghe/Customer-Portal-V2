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


# --- v2.28.0 (CP-01/CP-03): Retry-After for safe reads; writes never retried ---
from app.integrations.bamboo import client as client_module  # noqa: E402
from app.integrations.bamboo.client import (  # noqa: E402
    MAX_RETRY_AFTER_SECONDS,
    BambooHRWriteError,
    BambooHRWriteOutcomeUnknown,
)


def test_429_retry_after_seconds_is_honoured(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(client_module.time, "sleep", lambda s: sleeps.append(s))
    attempts = {"n": 0}

    def handler(request):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json=[])

    with _client(handler) as client:
        client.get_time_off_types()
    assert sleeps == [7.0]


def test_retry_after_is_capped(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(client_module.time, "sleep", lambda s: sleeps.append(s))
    responses = iter([httpx.Response(503, headers={"Retry-After": "9999"}), httpx.Response(200, json=[])])
    with _client(lambda r: next(responses)) as client:
        client.get_time_off_types()
    assert sleeps == [MAX_RETRY_AFTER_SECONDS]


def test_invalid_retry_after_falls_back_to_backoff(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(client_module.time, "sleep", lambda s: sleeps.append(s))
    responses = iter([httpx.Response(429, headers={"Retry-After": "soon"}), httpx.Response(200, json=[])])
    with _client(lambda r: next(responses)) as client:
        client.get_time_off_types()
    assert sleeps == [0]  # backoff_base_seconds=0 in _client


def test_read_only_custom_report_post_is_retried(monkeypatch):
    monkeypatch.setattr(client_module.time, "sleep", lambda s: None)
    attempts = {"n": 0}

    def handler(request):
        assert request.method == "POST" and request.url.path.endswith("/reports/custom")
        attempts["n"] += 1
        return httpx.Response(429) if attempts["n"] < 3 else httpx.Response(200, json={"employees": []})

    with _client(handler) as client:
        client.get_custom_report(title="t", fields=["4"])
    assert attempts["n"] == 3


@pytest.mark.parametrize("method_name", ["approve_time_off_request", "deny_time_off_request"])
@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_decision_posts_are_never_retried(monkeypatch, method_name, status_code):
    monkeypatch.setattr(client_module.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(status_code)

    with _client(handler) as client:
        with pytest.raises((BambooHRWriteError, BambooHRWriteOutcomeUnknown)):
            getattr(client, method_name)("123", note="n", bypass=True)
    assert calls["n"] == 1


@pytest.mark.parametrize("method_name", ["approve_time_off_request", "deny_time_off_request"])
def test_decision_transport_error_is_outcome_unknown_and_not_retried(method_name):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise httpx.ReadTimeout("timeout", request=request)

    with _client(handler) as client:
        with pytest.raises(BambooHRWriteOutcomeUnknown):
            getattr(client, method_name)("123", note="n", bypass=True)
    assert calls["n"] == 1
