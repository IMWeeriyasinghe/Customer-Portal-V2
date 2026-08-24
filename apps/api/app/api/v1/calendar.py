from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.user import User
from app.schemas.calendar import CalendarHolidaysOut, HolidayOut
from app.services.calendar_holidays import CalendarFetchError, fetch_holidays_cached

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("/holidays", response_model=CalendarHolidaysOut)
def read_holidays(
    response: Response,
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2000, le=2100),
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> CalendarHolidaysOut:
    """
    Sri Lanka public-holiday calendar - same data for every authenticated
    user regardless of role or client (matches legacy: the Calendar tab's
    include received no per-user Liquid variables at all). Safe to cache
    both server-side (fetch_holidays_cached) and in the browser (this
    response's own Cache-Control) since it's identical for every caller -
    unlike every other JSON endpoint in this API, which carries
    personalized/scoped data and must never be cached this way.
    """
    response.headers["Cache-Control"] = "public, max-age=3600"

    if not settings.public_holiday_ics_url:
        return CalendarHolidaysOut(year=year, configured=False, holidays=[])

    try:
        holidays = fetch_holidays_cached(settings.public_holiday_ics_url, year)
    except CalendarFetchError as exc:
        return CalendarHolidaysOut(year=year, configured=True, holidays=[], error=str(exc))

    return CalendarHolidaysOut(
        year=year,
        configured=True,
        holidays=[HolidayOut(date=h.holiday_date, name=h.name, category=h.category) for h in holidays],
        fetched_at=datetime.now(UTC),
    )
