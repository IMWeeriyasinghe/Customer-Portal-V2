"""Calendar holidays endpoint - portal-wide, honest when unconfigured (docs/qa/CALENDAR_PARITY.md)."""
import pytest

from app.core.config import Settings, get_settings
from app.main import app
from app.services import calendar_holidays

_INDEPENDENCE_DAY_ICS = (
    "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20260204\n"
    "SUMMARY:Independence Day\nEND:VEVENT\nEND:VCALENDAR\n"
)
_NEW_YEAR_ICS = (
    "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20270101\nSUMMARY:New Year\nEND:VEVENT\nEND:VCALENDAR\n"
)


@pytest.fixture(autouse=True)
def _clear_calendar_cache():
    """
    calendar_holidays._cache is a module-level, process-wide dict (by
    design - see its own docstring) so multiple tests in this file
    sharing the same fake ics_url/year would otherwise leak cached
    holidays between each other, exactly the kind of test-order-dependent
    flakiness a per-worker in-process cache risks. Clear it before AND
    after every test in this file so each test's fetch/failure behavior
    is observed in isolation, matching how the real per-worker cache
    starts empty on a fresh process too.
    """
    calendar_holidays._cache.clear()
    yield
    calendar_holidays._cache.clear()


def test_requires_authentication(client_factory):
    client = client_factory(None)
    assert client.get("/api/v1/calendar/holidays?year=2026").status_code == 401


def test_visible_to_a_user_with_no_client_relationship(client_factory, monkeypatch):
    """Matches legacy: the Calendar include receives no per-user scope variables at all."""
    ics_text = (
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20260204\n"
        "SUMMARY:Independence Day\nEND:VEVENT\nEND:VCALENDAR\n"
    )

    class FakeResponse:
        text = ics_text

        def raise_for_status(self):
            return None

    monkeypatch.setattr(calendar_holidays.httpx, "get", lambda *a, **k: FakeResponse())

    client = client_factory("no_relationship")
    response = client.get("/api/v1/calendar/holidays?year=2026")
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert len(body["holidays"]) == 1


def test_reports_unconfigured_honestly_when_no_ics_url_set(client_factory):
    unconfigured_settings = Settings(public_holiday_ics_url="")
    app.dependency_overrides[get_settings] = lambda: unconfigured_settings

    client = client_factory("client_user_a")
    body = client.get("/api/v1/calendar/holidays?year=2026").json()
    app.dependency_overrides.pop(get_settings, None)

    assert body["configured"] is False
    assert body["error"] is None
    assert body["holidays"] == []


def test_returns_parsed_holidays_when_configured(client_factory, monkeypatch):
    configured_settings = Settings(public_holiday_ics_url="https://example.invalid/ics")
    app.dependency_overrides[get_settings] = lambda: configured_settings

    ics_text = (
        "BEGIN:VCALENDAR\n"
        "BEGIN:VEVENT\n"
        "DTSTART;VALUE=DATE:20260204\n"
        "SUMMARY:Independence Day\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n"
    )

    class FakeResponse:
        text = ics_text

        def raise_for_status(self):
            return None

    monkeypatch.setattr(calendar_holidays.httpx, "get", lambda *a, **k: FakeResponse())

    client = client_factory("client_user_a")
    response = client.get("/api/v1/calendar/holidays?year=2026")
    app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["error"] is None
    assert len(body["holidays"]) == 1
    assert body["holidays"][0]["name"] == "Independence Day"
    assert body["holidays"][0]["category"] == "independence"


def test_reports_fetch_failure_without_crashing(client_factory, monkeypatch):
    configured_settings = Settings(public_holiday_ics_url="https://example.invalid/ics")
    app.dependency_overrides[get_settings] = lambda: configured_settings

    def raise_error(*args, **kwargs):
        raise calendar_holidays.httpx.ConnectError("boom")

    monkeypatch.setattr(calendar_holidays.httpx, "get", raise_error)

    client = client_factory("client_user_a")
    response = client.get("/api/v1/calendar/holidays?year=2026")
    app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["holidays"] == []
    assert body["error"] is not None


def test_serves_stale_holidays_on_fetch_failure_when_cache_already_populated(client_factory, monkeypatch):
    """
    The new stale-on-failure fallback (fetch_holidays_cached): a transient
    upstream failure must never wipe out or hide already-cached holiday
    data - it degrades to serving what's cached, not to an empty error
    response, once something has been successfully cached at least once.
    """
    configured_settings = Settings(public_holiday_ics_url="https://example.invalid/ics")
    app.dependency_overrides[get_settings] = lambda: configured_settings
    client = client_factory("client_user_a")

    ics_text = (
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20260204\n"
        "SUMMARY:Independence Day\nEND:VEVENT\nEND:VCALENDAR\n"
    )

    class FakeResponse:
        text = ics_text

        def raise_for_status(self):
            return None

    monkeypatch.setattr(calendar_holidays.httpx, "get", lambda *a, **k: FakeResponse())
    first = client.get("/api/v1/calendar/holidays?year=2026")
    assert first.json()["holidays"] != []

    def raise_error(*args, **kwargs):
        raise calendar_holidays.httpx.ConnectError("boom")

    monkeypatch.setattr(calendar_holidays.httpx, "get", raise_error)
    second = client.get("/api/v1/calendar/holidays?year=2026")
    app.dependency_overrides.pop(get_settings, None)

    assert second.status_code == 200
    body = second.json()
    assert body["configured"] is True
    assert body["error"] is None  # stale-but-served, not surfaced as a failure
    assert len(body["holidays"]) == 1
    assert body["holidays"][0]["name"] == "Independence Day"


def test_holidays_endpoint_sets_public_cache_control_header(client_factory, monkeypatch):
    configured_settings = Settings(public_holiday_ics_url="https://example.invalid/ics")
    app.dependency_overrides[get_settings] = lambda: configured_settings

    ics_text = _INDEPENDENCE_DAY_ICS

    class FakeResponse:
        text = ics_text

        def raise_for_status(self):
            return None

    monkeypatch.setattr(calendar_holidays.httpx, "get", lambda *a, **k: FakeResponse())
    client = client_factory("client_user_a")
    response = client.get("/api/v1/calendar/holidays?year=2026")
    app.dependency_overrides.pop(get_settings, None)

    assert response.headers["cache-control"] == "public, max-age=3600"


class TestFetchHolidaysCached:
    """Direct unit tests of the caching wrapper itself, independent of the HTTP layer."""

    def test_second_call_within_ttl_does_not_refetch(self, monkeypatch):
        calendar_holidays._cache.clear()
        call_count = {"n": 0}
        ics_text = _INDEPENDENCE_DAY_ICS

        class FakeResponse:
            text = ics_text

            def raise_for_status(self):
                return None

        def fake_get(*a, **k):
            call_count["n"] += 1
            return FakeResponse()

        monkeypatch.setattr(calendar_holidays.httpx, "get", fake_get)

        first = calendar_holidays.fetch_holidays_cached("https://example.invalid/ics", 2026)
        second = calendar_holidays.fetch_holidays_cached("https://example.invalid/ics", 2026)

        assert call_count["n"] == 1  # second call was a cache hit
        assert first == second

    def test_expired_ttl_triggers_a_fresh_fetch(self, monkeypatch):
        calendar_holidays._cache.clear()
        call_count = {"n": 0}
        ics_text = _INDEPENDENCE_DAY_ICS

        class FakeResponse:
            text = ics_text

            def raise_for_status(self):
                return None

        def fake_get(*a, **k):
            call_count["n"] += 1
            return FakeResponse()

        monkeypatch.setattr(calendar_holidays.httpx, "get", fake_get)

        calendar_holidays.fetch_holidays_cached("https://example.invalid/ics", 2026, ttl_seconds=0.0)
        calendar_holidays.fetch_holidays_cached("https://example.invalid/ics", 2026, ttl_seconds=0.0)

        assert call_count["n"] == 2  # TTL of 0 means every call is treated as expired

    def test_different_years_and_urls_do_not_collide_in_the_cache(self, monkeypatch):
        calendar_holidays._cache.clear()
        ics_text_2026 = _INDEPENDENCE_DAY_ICS
        ics_text_2027 = _NEW_YEAR_ICS

        def fake_get(url, *a, **k):
            class FakeResponse:
                text = ics_text_2026 if "2026" in url else ics_text_2027

                def raise_for_status(self):
                    return None

            return FakeResponse()

        monkeypatch.setattr(calendar_holidays.httpx, "get", fake_get)

        result_2026 = calendar_holidays.fetch_holidays_cached("https://example.invalid/ics-2026", 2026)
        result_2027 = calendar_holidays.fetch_holidays_cached("https://example.invalid/ics-2027", 2027)

        assert result_2026[0].name == "Independence Day"
        assert result_2027[0].name == "New Year"
        assert len(calendar_holidays._cache) == 2
