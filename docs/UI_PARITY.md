# UI Parity Record

This file tracks legacy-to-new screen evidence and parity status, per FLOW.md §4 and §19. It is seeded from Gate 0 discovery and filled in per-screen as Gate 4/5 implementation lands.

## Global shell (header, footer, nav, branding)

- **Legacy evidence**: `web-templates/header`, `web-templates/footer`, `web-templates/breadcrumbs`, `web-templates/page-header`, `web-files/dt.global-tokens.css`, `theme.css`, `portalbasictheme.css`.
- **Branding tokens confirmed**: brand gradient `#c81e1e → #f97316 → #fb923c`; neutral text `#0f172a`/`#1e293b`/`#64748b`; surfaces `#ffffff`/`#f9fafb`/`#f3f4f6`; borders `#e5e7eb`/`#d1d5db`/`#9ca3af`; spacing scale `0.5rem`–`2rem`; radii `0.5–1.25rem`/pill; font sizes `0.75–1.125rem`, weights 400–900.
- **New implementation**: pending Gate 4. Plan: port tokens verbatim into a Tailwind/CSS-variables theme so the new UI is visually consistent with the legacy brand from the first screen.
- **Status**: Not started.

## Dashboard

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Hero carousel | `ds_portalannouncement` rows with `ds_displayarea=Hero`, active/date-windowed, auto-fallback to a welcome slide when none active | Pending | Not started | — |
| News feed | MSN-style masonry grid, `ds_displayarea=News`, date-windowed, "View all" link, right-rail "Latest" list capped at 8 | Pending | Not started | — |
| Data source | Dataverse `ds_portalannouncement` | New `portal_announcements` table (admin-managed) | Not started | Table added to the launch schema specifically to preserve this capability (see plan) |

## Assigned Staff

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Data fields | Name, role/job title, client (admin), division, email, phone, DOB, hire date, BP name, manager name/email, work pattern, public holiday calendar, avatar/initials | Pending | Not started | — |
| Search | Global client-side text search across name/role/client/division/email (admin) or name/role/email (non-admin) | Pending — will be server-enforced query, not client-side-only | Not started | Enhancement: search executed/authorized server-side so scope can't be widened by DOM manipulation |
| Filters | Cascading role dropdown + client dropdown (admin only) | Pending | Not started | — |
| Sort | Sortable by name/role/client, no default selection (stable fallback order = name A–Z) | Pending | Not started | — |
| Pagination | Page-size selector, prev/next, numbered buttons with ellipsis | Pending | Not started | — |
| Detail drawer | Slide-in panel on row click/Enter, with avatar/initials fallback | Pending | Not started | — |
| Status filter | Exact Dataverse option-set match (`121910000`=Active), not substring | Pending — will use an explicit `status` enum, not a string match | Not started | — |
| Duplicate/bench handling | Client-side dedupe of duplicate current-assignment rows and stale "Internal Bench" suppression (defense-in-depth over a known backend data issue) | Pending — the new sync (Gate 3) fixes this at the source via idempotent upserts and status/effective-date history, so this client-side workaround should not be needed | Not started | Enhancement: root-cause fix in Gate 3 sync instead of a UI patch |

## Leave (balances + requests) — rebuilt from "Leave MI" evidence

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Leave balances | Employee Balances table with paging/sort/filter, preserves source units | Pending | Not started | — |
| Leave requests/history | Recent Requests table with paging/sort/filter | Pending | Not started | — |
| KPIs/breakdowns/charts | Present in legacy Leave MI | Deferred beyond initial P0 slice unless time allows; core balance/request data takes priority | Not started | — |
| Admin "view as" a client | **Anti-pattern**: `?dtClient=<guid>` query string + `localStorage` | Server-side audited `view_as_sessions`, no client-controllable scope | Not started | Required fix — FLOW.md §5 explicitly forbids the legacy pattern |

## Admin

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Client selector / view-as | Evidence limited (see Leave anti-pattern above); Admin web template source not exported in this clone | Server-side audited view-as, mandatory reason, visible in UI | Not started | — |
| Relationship management | Evidence via table-permissions only (`ds_clientuserassignment`, `ds_portalroleassignment`) | Grant/revoke `CLIENT_USER`/`CLIENT_MANAGER`/`DIJI_CS`/`DIJI_BP` relationships | Not started | — |

## Access Denied / Page Not Found

- **Legacy evidence**: `web-pages/access-denied`, `web-pages/page-not-found` (both have exported `.copy.html`/`.custom_css.css`/`.custom_javascript.js`, not yet read in detail).
- **New implementation**: pending Gate 4, trivial Next.js error/not-found pages carrying the same branding.
- **Status**: Not started.

## Deferred screens (not in P0 — see plan's page-parity matrix for full rationale)

- **Profile** — no dedicated FLOW.md P0 capability; `/me` + header cover the "who am I" need.
- **Search** — cross-portal search, convenience feature, not core workflow.
- **Calendar** — Sri Lanka public-holiday calendar via an external Power Automate flow (hardcoded invoke URL in legacy JS — needs a real re-plumbing decision, not a copy).
- **Certifications** — employee certification tracking; real functionality, not confirmed unused, needs business confirmation.
- **Shift Times** — work-pattern/shift-coverage table; same status as Certifications.
- **FAQs** — static searchable FAQ accordion.
- **Resources** — searchable document/link library.

None of these are marked "confirmed unused." They are carried in `docs/DELIVERY_STATUS.md` as explicit deferrals pending business approval, not silently dropped.
