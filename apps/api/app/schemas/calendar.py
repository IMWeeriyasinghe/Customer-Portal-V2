from datetime import date, datetime

from pydantic import BaseModel


class HolidayOut(BaseModel):
    date: date
    name: str
    category: str


class CalendarHolidaysOut(BaseModel):
    year: int
    configured: bool
    holidays: list[HolidayOut]
    # Set only when configured=True and the upstream feed fetch itself failed
    # (distinct from "not configured" - the frontend renders each differently).
    error: str | None = None
    # Set only on a successful live fetch (never on a cached/failed/
    # unconfigured response) - lets the UI show "loaded just now" style
    # freshness rather than implying data is live when it might be stale.
    fetched_at: datetime | None = None
