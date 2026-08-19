from datetime import date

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
