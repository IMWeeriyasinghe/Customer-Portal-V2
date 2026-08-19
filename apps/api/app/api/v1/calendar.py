from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.models.user import User
from app.schemas.calendar import CalendarHolidaysOut, HolidayOut
from app.services.calendar_holidays import CalendarFetchError, fetch_holidays

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("/holidays", response_model=CalendarHolidaysOut)
def read_holidays(
    year: int = Query(default_factory=lambda: datetime.now(UTC).year, ge=2000, le=2100),
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> CalendarHolidaysOut:
    """
    Sri Lanka public-holiday calendar - same data for every authenticated
    user regardless of role or client (matches legacy: the Calendar tab's
    include received no per-user Liquid variables at all).
    """
    if not settings.public_holiday_ics_url:
        return CalendarHolidaysOut(year=year, configured=False, holidays=[])

    try:
        holidays = fetch_holidays(settings.public_holiday_ics_url, year)
    except CalendarFetchError as exc:
        return CalendarHolidaysOut(year=year, configured=True, holidays=[], error=str(exc))

    return CalendarHolidaysOut(
        year=year,
        configured=True,
        holidays=[HolidayOut(date=h.holiday_date, name=h.name, category=h.category) for h in holidays],
        fetched_at=datetime.now(UTC),
    )
