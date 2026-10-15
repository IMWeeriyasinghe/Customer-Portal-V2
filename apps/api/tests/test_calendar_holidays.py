"""ICS parsing/categorization tests - ported from legacy dt.calendar.js (docs/qa/CALENDAR_PARITY.md)."""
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


def test_strips_the_feed_s_redundant_country_prefix():
    ics = (
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20260204\n"
        "SUMMARY;LANGUAGE=en-us:Sri Lanka: National Day\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    holidays = parse_ics(ics)
    assert holidays[0].name == "National Day"


# Every holiday name actually observed in the real
# https://www.officeholidays.com/ics/sri-lanka feed at the time this pass
# was built (captured 2026-08-19), after the "Sri Lanka: " prefix is
# stripped - a regression guard so the keyword lists never silently drop
# a real holiday the feed currently returns.
REAL_FEED_HOLIDAY_NAMES = [
    "Duruthu Full Moon Poya",
    "Tamil Thai Pongal Day",
    "Navam Full Moon Poya",
    "National Day",
    "Mahasivarathri Day",
    "Madin Full Moon Poya",
    "Id-Ul-Fitr",
    "Bak Full Moon Poya",
    "Good Friday",
    "Sinhala and Tamil New Year Eve",
    "Sinhala and Tamil New Year",
    "Labour Day",
    "Idul Adha",
    "Vesak Full Moon Poya (in lieu)",
    "Vesak Full Moon Poya Holiday",
    "Vesak Full Moon Poya",
    "Poson Full Moon Poya",
    "Esala Full Moon Poya",
    "Milad-Un-Nabi",
    "Nikini Full Moon Poya",
    "Binara Full Moon Poya",
    "Vap Full Moon Poya",
    "Deepavali Festival Day",
    "Ill Full Moon Poya",
    "Unduvap Full Moon Poya",
    "Christmas Day",
]


def test_every_real_feed_holiday_name_is_recognized_as_mandated():
    for name in REAL_FEED_HOLIDAY_NAMES:
        assert is_mandated_public_holiday(name) is True, f"{name!r} was not recognized as a mandated holiday"
        assert categorize(name) != "other", f"{name!r} fell through to the 'other' category"
