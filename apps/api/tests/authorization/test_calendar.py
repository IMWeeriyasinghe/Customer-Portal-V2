"""Calendar holidays endpoint - portal-wide, honest when unconfigured (docs/CALENDAR_PARITY.md)."""
from app.core.config import Settings, get_settings
from app.main import app
from app.services import calendar_holidays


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
