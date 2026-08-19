"""ICS parsing/categorization tests - ported from legacy dt.calendar.js (docs/CALENDAR_PARITY.md)."""
from datetime import date

from app.services.calendar_holidays import categorize, is_mandated_public_holiday, parse_ics

SAMPLE_ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260101
SUMMARY:Duruthu Full Moon Poya Day
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260214
SUMMARY:Valentine's Day
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260214
SUMMARY:Valentine's Day
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20260204
SUMMARY:Independence Day
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20261225
SUMMARY:Christmas Day
END:VEVENT
END:VCALENDAR
"""


def test_parse_ics_extracts_mandated_holidays_only():
    holidays = parse_ics(SAMPLE_ICS)
    names = {h.name for h in holidays}
    assert "Duruthu Full Moon Poya Day" in names
    assert "Independence Day" in names
    assert "Christmas Day" in names
    # Not a mandated public holiday - filtered out.
    assert "Valentine's Day" not in names


def test_parse_ics_dedupes_and_sorts_chronologically():
    holidays = parse_ics(SAMPLE_ICS)
    dates = [h.holiday_date for h in holidays]
    assert dates == sorted(dates)
    assert dates[0] == date(2026, 1, 1)


def test_parse_ics_handles_line_folding():
    folded = (
        "BEGIN:VCALENDAR\n"
        "BEGIN:VEVENT\n"
        "DTSTART;VALUE=DATE:20260215\n"
        "SUMMARY:Sinhala and Tamil New \n"
        " Year Day\n"
        "END:VEVENT\n"
        "END:VCALENDAR\n"
    )
    holidays = parse_ics(folded)
    assert len(holidays) == 1
    assert holidays[0].name == "Sinhala and Tamil New Year Day"


def test_categorize_matches_expected_buckets():
    assert categorize("Vesak Full Moon Poya Day") == "poya"
    assert categorize("Independence Day") == "independence"
    assert categorize("Sinhala and Tamil New Year") == "newyear"
    assert categorize("Christmas Day") == "christmas"
    assert categorize("International Workers' Day") == "other"


def test_is_mandated_public_holiday_rejects_non_holidays():
    assert is_mandated_public_holiday("Vesak Full Moon Poya Day") is True
    assert is_mandated_public_holiday("Valentine's Day") is False
