"""
Sri Lanka public-holiday calendar (docs/qa/CALENDAR_PARITY.md).

Legacy (dt.calendar.js) fetched a raw ICS document directly from the
browser, via a Power Automate HTTP-trigger URL with a live SAS signature
hardcoded in client JS, proxying https://www.officeholidays.com/ics/sri-lanka
(confirmed by the webtemplate's own HTML comment and, independently, by
the real feed's content). V2 fixes the secret-in-client-code anti-pattern
by fetching the same public officeholidays.com feed directly, server-side
- there is no secret in this feed (plain GET, no auth), so no proxy layer
is needed; the URL still lives only in server settings
(PUBLIC_HOLIDAY_ICS_URL) purely so it can be swapped/disabled without a
code change, not because it's sensitive.

ICS parsing and the "mandated public holiday" keyword filter are ported
from dt.calendar.js's parseICS()/isMandatedPublicHoliday()/categorize(),
with the keyword lists verified against the real feed's actual holiday
names (fetched during this pass) rather than guessed.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from datetime import date

import httpx

# Category keyword lists, ported from dt.calendar.js's categorize(). Order
# matters - first match wins, same as legacy.
_CATEGORY_KEYWORDS: list[tuple[str, list[str]]] = [
    ("poya", ["poya", "vesak", "vesakha"]),
    ("independence", ["independence", "national day"]),
    ("newyear", ["sinhala", "tamil new year", "new year"]),
    (
        "religious",
        [
            "milad",
            "hajj",
            "ramazan",
            "ramadan",
            "id-ul-fitr",
            "idul fitr",
            "id-ul-adha",
            "idul adha",
            "eid",
            "deepavali",
            "diwali",
            "sivarathri",
            "sivaratri",
            "shivrathri",
            "shivratri",
            "good friday",
            "easter",
        ],
    ),
    ("cultural", ["thai pongal", "pongal", "may day", "labour day", "labor day"]),
    ("christmas", ["christmas"]),
]


def categorize(name: str) -> str:
    normalized = name.lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(k in normalized for k in keywords):
            return category
    return "other"


# Keyword allow-list for "is this actually a mandated public holiday", a
# simplified port of legacy's isMandatedPublicHoliday(). Poya days are
# always included (legacy: unconditionally, any weekday).
_MANDATED_KEYWORDS = [
    "poya",
    "vesak",
    "independence",
    "national day",
    "sinhala",
    "tamil new year",
    "new year",
    "may day",
    "labour day",
    "labor day",
    "milad",
    "christmas",
    "thai pongal",
    "pongal",
    "deepavali",
    "diwali",
    "good friday",
    "id-ul-fitr",
    "idul fitr",
    "id-ul-adha",
    "idul adha",
    "eid",
    "sivarathri",
    "sivaratri",
    "shivrathri",
    "shivratri",
]


def is_mandated_public_holiday(name: str) -> bool:
    normalized = name.lower()
    return any(k in normalized for k in _MANDATED_KEYWORDS)


@dataclass
class Holiday:
    holiday_date: date
    name: str
    category: str


_DTSTART_RE = re.compile(r"^DTSTART[^:]*:(\d{4})(\d{2})(\d{2})")
_SUMMARY_RE = re.compile(r"^SUMMARY[^:]*:(.*)$")


_COUNTRY_PREFIX_RE = re.compile(r"^Sri Lanka:\s*", re.IGNORECASE)


def _unescape_ics_text(value: str) -> str:
    unescaped = (
        value.replace("\\n", " ")
        .replace("\\N", " ")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )
    # The real officeholidays.com feed prefixes every SUMMARY with
    # "Sri Lanka: " - redundant given the page's own "Sri Lanka" heading.
    return _COUNTRY_PREFIX_RE.sub("", unescaped)


def _unfold_ics_lines(text: str) -> list[str]:
    """RFC5545 line unfolding: a line starting with a space/tab continues the previous line."""
    raw_lines = text.replace("\r\n", "\n").split("\n")
    unfolded: list[str] = []
    for line in raw_lines:
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def parse_ics(text: str) -> list[Holiday]:
    """Extracts (date, name) pairs from VEVENT blocks, filtered to mandated holidays, deduped by date+name."""
    lines = _unfold_ics_lines(text)
    events: list[Holiday] = []
    in_event = False
    current_date: date | None = None
    current_name: str | None = None

    for line in lines:
        if line.startswith("BEGIN:VEVENT"):
            in_event = True
            current_date = None
            current_name = None
            continue
        if line.startswith("END:VEVENT"):
            if in_event and current_date and current_name and is_mandated_public_holiday(current_name):
                events.append(
                    Holiday(holiday_date=current_date, name=current_name, category=categorize(current_name))
                )
            in_event = False
            continue
        if not in_event:
            continue

        dt_match = _DTSTART_RE.match(line)
        if dt_match:
            year, month, day = (int(g) for g in dt_match.groups())
            try:
                current_date = date(year, month, day)
            except ValueError:
                current_date = None
            continue

        summary_match = _SUMMARY_RE.match(line)
        if summary_match:
            current_name = _unescape_ics_text(summary_match.group(1))

    # Dedupe by (date, name), then sort chronologically - matches legacy.
    seen: set[tuple[date, str]] = set()
    deduped: list[Holiday] = []
    for holiday in events:
        key = (holiday.holiday_date, holiday.name)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(holiday)
    deduped.sort(key=lambda h: h.holiday_date)
    return deduped


class CalendarFetchError(Exception):
    pass


def fetch_holidays(ics_url: str, year: int, timeout_seconds: float = 10.0) -> list[Holiday]:
    """Fetches and parses the configured ICS feed (a plain public GET). Raises CalendarFetchError on failure."""
    try:
        response = httpx.get(ics_url, timeout=timeout_seconds, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise CalendarFetchError(f"Could not reach the holiday calendar feed: {exc}") from exc

    text = response.text
    if not text.strip().startswith("BEGIN:VCALENDAR"):
        raise CalendarFetchError("Holiday calendar feed returned an unexpected response")

    return [h for h in parse_ics(text) if h.holiday_date.year == year]


# Public holidays are effectively static (a handful of announced dates per
# year, changed maybe once in a while by government notice) but were
# previously re-fetched from officeholidays.com on every single
# /api/v1/calendar/holidays request - a real, uncached external network
# round trip on every Calendar page load. This in-process, per-worker
# cache (gunicorn runs multiple separate worker *processes* here, not
# threads, so each keeps its own copy - expected and fine, no Redis/shared
# cache needed for effectively-static, non-personalized data) removes that
# round trip for the vast majority of requests.
#
# The route handler that calls fetch_holidays_cached() is a sync `def`,
# which FastAPI/Starlette runs in a thread-pool executor per worker
# process (not on an async event loop) - a plain threading.Lock is
# therefore the correct primitive here. If this code path is ever changed
# to `async def`, a blocking threading.Lock would stall the event loop and
# must be replaced with an asyncio.Lock/task-dedup mechanism instead.
_CACHE_TTL_SECONDS = 43_200.0  # 12 hours - static data, long TTL is safe
_cache: dict[tuple[str, int], tuple[float, list[Holiday]]] = {}
_cache_lock = threading.Lock()


def fetch_holidays_cached(
    ics_url: str, year: int, timeout_seconds: float = 10.0, ttl_seconds: float = _CACHE_TTL_SECONDS
) -> list[Holiday]:
    """
    Cached wrapper around fetch_holidays() - see module cache above for
    why a plain in-process dict + threading.Lock is the right tool here.

    A transient upstream failure never poisons the cache: if the feed
    fetch fails and a (possibly stale/expired) cached entry already
    exists, that stale entry is served instead of propagating the error -
    stale holiday data is far better UX than a broken Calendar page for
    what is, in practice, near-permanent data. Only when there is no
    cached entry at all (e.g. the very first request after a worker
    starts, and the feed happens to be down) does the CalendarFetchError
    propagate to the caller, matching fetch_holidays()'s existing
    contract exactly.
    """
    key = (ics_url, year)

    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None and (time.monotonic() - cached[0]) < ttl_seconds:
            return cached[1]

    try:
        holidays = fetch_holidays(ics_url, year, timeout_seconds=timeout_seconds)
    except CalendarFetchError:
        with _cache_lock:
            stale = _cache.get(key)
        if stale is not None:
            return stale[1]
        raise

    with _cache_lock:
        _cache[key] = (time.monotonic(), holidays)
    return holidays
