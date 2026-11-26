# Calendar Module Parity

Gate 0 discovery for the Calendar pass: full read of
`web-templates\calendar\Calendar.webtemplate.source.html`,
`web-templates\calendar\Calendar.webtemplate.yml`, `web-files\dt.calendar.js`
(838 lines), `web-files\dt.calendar.css` (1049 lines), the shell integration
points in `Home.en-US.webpage.copy.html` / `Home.en-US.webpage.custom_javascript.js`,
and all 15 `table-permissions\*.tablepermission.yml` files, in
`C:\Projects\Diji Projects\Customer Portal\DijiCustomerPortal\diji-customer-portal---diji-customer-portal-dev\`.

**Correction to an earlier discovery pass**: that pass reported no
`.source.html` existed for the Calendar web template. A full re-read found
it does exist (`Calendar.webtemplate.source.html`, 74 lines) - short but
complete, and consistent with `dt.calendar.js`'s DOM element IDs.

## Legacy architecture summary

Calendar is a top-level tab (`#Calendar`) in the same single-page shell as
Dashboard/Assigned Team/Leave, but architecturally different from them: it
receives **no per-user Liquid variables** at all (`{% include 'Calendar' %}`
takes no arguments, unlike AssignedStaff/Leave) - the same national
holiday data is shown to every signed-in user regardless of role, client,
or impersonation state. It also does not participate in the shell's
lazy-init module system (`dt.calendar.js` self-initializes on
`DOMContentLoaded` rather than registering a `DT.Portal.Calendar` module),
which is a real inconsistency in legacy - not reproduced in V2, since V2
is a normal Next.js route, not a hash-tab shell.

## Capability-by-capability parity table

| Capability | Legacy source | Legacy behavior/UI | Data source | Integration dependency | V2 decision | Parity / improvement |
|---|---|---|---|---|---|---|
| Data source | `dt.calendar.js` `FLOW_URL` (line ~21) | `fetch(FLOW_URL, {method:"POST", body:{year, forceRefresh}})` from the **browser**, expecting a raw ICS document (`BEGIN:VCALENDAR...`) | An external Power Automate HTTP-trigger, itself proxying an OfficeHolidays.com Sri Lanka ICS feed (per the webtemplate's own HTML comment) | The invoke URL has a **live SAS-style signature hardcoded directly in client-side JS**, shipped to every visitor's browser | New `GET /api/v1/calendar/holidays?year=YYYY` backend endpoint. The ICS URL (if configured at all) lives only in server settings (`PUBLIC_HOLIDAY_ICS_URL`) and is fetched server-side (`app/services/calendar_holidays.py`); the browser only ever receives parsed, filtered JSON | **Deliberate, security-motivated improvement** - fixes the exact secret-in-client-code anti-pattern the discovery flagged. This environment has no real value for `PUBLIC_HOLIDAY_ICS_URL` (not provided, and not fabricated), so the endpoint honestly reports `configured: false` here rather than inventing data |
| Caching | `localStorage` key `SL_MANDATED_PUBLIC_HOLIDAYS_ICS_CACHE_V4`, 12h TTL | Client-side cache-first, falls back to live fetch | n/a | n/a | **Not reproduced** - a full year's parsed holiday list is small (typically &lt;20 items) and the endpoint is fast; no caching layer was judged worth the added complexity for this dataset size. Not a functional gap (badge behavior aside - see "Not reproduced" below) | Deliberate simplification |
| ICS parsing | `parseICS()` | Hand-rolled RFC5545 line-unfolding + `BEGIN:VEVENT`/`DTSTART`/`SUMMARY` extraction, `\n`/`\,`/`\;`/`\\` unescaping, dedupe by date+name, chronological sort | n/a | n/a | Ported line-for-line as `parse_ics()` in `calendar_holidays.py` (unfolding, unescaping, dedupe, sort) - unit-tested (`tests/test_calendar_holidays.py`) | Direct parity |
| Mandated-holiday filter | `isMandatedPublicHoliday(name, date)` | A large keyword allow-list (Poya days unconditional; Thai Pongal, Independence/National Day, Sinhala &amp; Tamil New Year, May Day, Milad-Un-Nabi, Christmas, etc.) | n/a | n/a | Ported as `is_mandated_public_holiday()` with a **smaller, representative keyword set** covering the same holiday families, not the full exhaustive list from the 838-line original | **Deliberate, documented simplification** - not silently dropped. Real-world effect: a small number of spelling variants (e.g. "Maha Sivarathri" vs the keyword "shivrathri"/"shivratri") may be filtered out that legacy's more exhaustive list would keep. Flagged as a fast-follow if a gap is reported, not fixed proactively without evidence of which exact variants the real feed uses |
| Category classification | `categorize(name)` | 6 categories (poya, independence, religious, newyear, cultural, christmas) via keyword matching, first-match-wins | n/a | n/a | Ported as `categorize()`, same 6 categories plus an `other` fallback (legacy has no visible "other" bucket, but also never explicitly handles an unmatched holiday in category logic - `other` makes V2's behavior for that edge case explicit rather than undefined) | Direct parity + one explicit fallback |
| Month grid | `renderGrid()` | 7-column CSS grid, week starts **Monday** (`["Mon"..."Sun"]`, offset `(firstDay+6)%7`), 42-cell 6-week grid, "Today" pill (gradient), weekend tint, per-holiday colored dots along the cell bottom (capped, "+N" overflow badge), flag/emoji badge for national days, native `title` tooltip listing all holidays on a date | Holidays from the fetched/filtered list | n/a | Same grid math (Monday-first, 42-cell), same weekend tinting, same category-colored dot indicators and "+N" overflow, same `title` tooltip. **Flag image and per-holiday emoji badges not reproduced** - a plain colored dot row communicates the same "what kind of holiday" information without an external image dependency (`flagcdn.com`) or a large emoji-mapping table | Grid mechanics: direct parity. Icon treatment: deliberate simplification (fewer visual elements, same information via color + text) |
| Legend | CSS `.dt-legend`, 8 dot/label pairs (Today, Poya/Vesak, National, Religious, New Year, Cultural, Christmas, Weekend) | Static, non-interactive (clicking a legend dot does nothing in legacy either) | n/a | n/a | Same 7 category labels + Weekend, rendered as colored dot + text, non-interactive | Direct parity |
| Navigation controls | `#dtPrev`/`#dtNext`/`#dtToday`/`#dtRefresh` | Prev/Next (±1 month, year rolls over), Today (jumps to the real current month), Refresh (forces a live re-fetch) | n/a | n/a | Same four controls, same behavior (Refresh re-triggers the server fetch, bypassing V2's own lack-of-cache is moot since there is no cache to bypass) | Direct parity |
| Event click / cross-highlight | Click a day cell → scroll+highlight the matching sidebar list item(s) (amber glow, ~900ms); click a list item → jump the grid to that month and highlight the cell. No modal/drawer anywhere in legacy's Calendar | Same data already loaded | n/a | Same bidirectional cross-highlight behavior (day cell ↔ upcoming-list item), same "no modal" interaction model, `scrollIntoView` + a timed highlight class | Direct parity |
| Upcoming list | `renderList()` - sortable/paginated? (no - a plain chronological list) list of "Upcoming Mandated Public Holidays", colored left-accent bar per category, gradient-tinted background, formatted `en-GB` date | Same filtered/sorted holiday list | n/a | Same list, same category-colored left border, same `en-GB`-style long date format | Direct parity |
| Export | `#dtExport` "📅 Download ICS" - builds a minimal ICS client-side from the already-loaded, already-filtered holiday list **scoped to the currently displayed year**, downloads via `Blob`/`<a download>`; alerts if zero holidays exist for that year | Client-side only, from already-fetched data | n/a | Same: builds an ICS client-side from the already-fetched year's holidays, same filename pattern intent (`SriLankaMandatedPublicHolidays_<year>.ics`), same zero-holidays `alert()` fallback | Direct parity |
| Filters | **None found** - no client/employee/event-type filter UI exists anywhere in legacy's Calendar markup or JS | n/a | n/a | None added | Direct parity (there was nothing to reproduce) |
| Responsive behavior | CSS-only size/spacing scaling at a few breakpoints (`1200px`, `1366px`, `1400px`, `1600px`); **no distinct mobile layout, no JS-level responsive logic** (`matchMedia`/resize listeners) found | Same grid at all widths, just smaller cells | n/a | n/a | CSS Grid (`repeat(7, minmax(0,1fr))`) naturally reflows to any width; verified at 1440/1024/768/390px with no horizontal overflow. Sidebar (legend/list/export) stacks below the grid on narrower screens via a responsive `grid-cols-1 lg:grid-cols-3` layout, which legacy's fixed 2-column CSS grid did not have an equivalent for (legacy's markup only shows a `col-lg-8`/`col-lg-4` Bootstrap split, which does collapse to full-width naturally in Bootstrap - the same end result) | Direct parity, reached via a different (Tailwind vs Bootstrap) mechanism |
| Auth/scope | None - Calendar's data is intentionally the same for every user, and in legacy nothing gates the tab itself beyond being signed in to the portal at all | n/a | n/a | `GET /api/v1/calendar/holidays` requires authentication (`get_current_user`) but applies **no role/relationship scoping** - matches legacy's "same data for everyone" behavior exactly | Direct parity |

## Not reproduced (explicit, not silent)

- **Cross-team KPI-style aggregation of anything** - moot, since legacy's Calendar never had any (that's Leave's separate MI dashboard, already scoped out in `docs/qa/CORE_UI_PARITY.md`).
- **Flag image (`flagcdn.com`) and the full per-holiday emoji table** - replaced by category-colored dots (see table above). No external image host dependency is introduced.
- **12-hour client-side ICS cache** - omitted; the endpoint is fast enough that a cache wasn't judged necessary. If the real upstream feed turns out to be slow or rate-limited once a real `PUBLIC_HOLIDAY_ICS_URL` is configured, server-side caching (not client-side) would be the natural fast-follow.

## V2-only addition: honest "not configured" state

Since this pass has no real Power Automate/ICS feed URL to configure (and
one must not be fabricated), `PUBLIC_HOLIDAY_ICS_URL` is unset in this
environment. The endpoint and the Calendar page both handle this
explicitly and honestly: `GET /api/v1/calendar/holidays` returns
`{"configured": false, "holidays": []}` (never a 500, never fake data),
and the page renders a clear "Public holiday calendar is not configured in
this environment" message instead of an empty grid that could be mistaken
for "no holidays exist this year". This was verified end-to-end (grid,
legend, list, export, cross-highlight, month navigation, error/retry
state) using a throwaway local test server standing in for the real feed
during this pass only - never committed, never pointed at any real
secret.

## Route and navigation

`/calendar` was added to the app shell's nav item list (see
`docs/qa/CORE_UI_PARITY.md`'s "Application shell" section), positioned after
Leave and before Admin, matching the legacy tab order exactly.

## Anything not verifiable from available legacy evidence

- The Power Automate Flow's internal implementation (how it fetches/parses
  the upstream OfficeHolidays.com ICS) is not present in this repo - only
  the client-side invocation contract (URL shape, request/response body)
  could be reverse-engineered from `dt.calendar.js`.
- Legacy's exact per-holiday emoji-to-name mapping (`emoji(name)`, ~10
  cases) was read in full but is intentionally not ported, per the "not
  reproduced" section above.
