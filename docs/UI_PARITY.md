# UI Parity Record

This file tracks legacy-to-new screen evidence and parity status, per FLOW.md §4 and §19. It is seeded from Gate 0 discovery and filled in per-screen as Gate 4/5 implementation lands.

## Global shell (header, footer, nav, branding)

- **Legacy evidence**: `web-templates/header`, `web-templates/footer`, `web-templates/breadcrumbs`, `web-templates/page-header`, `web-files/dt.global-tokens.css`, `theme.css`, `portalbasictheme.css`.
- **Branding tokens confirmed**: brand gradient `#c81e1e → #f97316 → #fb923c`; neutral text `#0f172a`/`#1e293b`/`#64748b`; surfaces `#ffffff`/`#f9fafb`/`#f3f4f6`; borders `#e5e7eb`/`#d1d5db`/`#9ca3af`; spacing scale `0.5rem`–`2rem`; radii `0.5–1.25rem`/pill; font sizes `0.75–1.125rem`, weights 400–900.
- **New implementation**: `apps/web/app/globals.css` ports the tokens verbatim as CSS variables; `apps/web/components/Header.tsx`/`Footer.tsx` provide the shell (brand gradient top bar, nav, footer).
- **Status**: Implemented. Layout structure is deliberately simpler than the legacy multi-partial template set (single header/footer instead of separate breadcrumbs/page-header partials) — acceptable simplification for the P0 slice, not a parity gap in anything user-visible yet since no page uses breadcrumbs.

## Dashboard

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Hero carousel | `ds_portalannouncement` rows with `ds_displayarea=Hero`, active/date-windowed, auto-fallback to a welcome slide when none active | Single hero item rendered (first active Hero row) with the same welcome fallback text; `apps/web/components/DashboardView.tsx` + `GET /api/v1/dashboard` | Implemented (simplified) | Enhancement/simplification: carousel rotation/arrows/dots not yet built — only the first Hero row renders. Multi-slide carousel deferred, not lost (data model supports multiple Hero rows via `sort_order`) |
| News feed | MSN-style masonry grid, `ds_displayarea=News`, date-windowed, "View all" link, right-rail "Latest" list capped at 8 | Responsive card grid of active News rows, same date-window/active filtering server-side | Implemented (simplified) | Simplification: plain responsive grid instead of the MSN masonry/feature-card sizing and right-rail; content and filtering parity preserved, visual treatment simplified for the P0 slice |
| Data source | Dataverse `ds_portalannouncement` | `portal_announcements` table (admin-managed) | Implemented (read path); admin write UI deferred to Gate 5 | Table added to the launch schema specifically to preserve this capability |
| Empty/loading/error states | Not observed in legacy JS beyond the welcome fallback | Explicit loading, empty-news, and API-error states in `DashboardView` | Implemented | — |

## Assigned Staff

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Data fields | Name, role/job title, client (admin), division, email, phone, DOB, hire date, BP name, manager name/email, work pattern, public holiday calendar, avatar/initials | Name, job title, client (admin); full field set (phone/DOB/hire date/BP/manager/photo) exists on the `Employee` model but the Gate 3 sync glue that populates those from BambooHR is not yet wired end-to-end | Implemented (core fields); extended fields pending Gate 3 glue completion | — |
| Search | Global client-side text search across name/role/client/division/email (admin) or name/role/email (non-admin) | Client-side search over a server-scoped result set (the API only ever returns the caller's visible employees, so search can't discover anything out of scope) | Implemented | Enhancement: security boundary is server-side scope, matching FLOW.md §4 rule 7 — search itself stays client-side over already-authorized data, same responsiveness as legacy |
| Filters | Cascading role dropdown + client dropdown (admin only) | Role dropdown (everyone) + client dropdown (admin only), options derived from the scoped result set | Implemented | — |
| Sort | Sortable by name/role/client, no default selection (stable fallback order = name A–Z) | Same: clickable column headers, ascending/descending toggle, stable name-A–Z fallback when nothing selected | Implemented | — |
| Pagination | Page-size selector, prev/next, numbered buttons with ellipsis | Page-size selector + prev/next + "Page X of Y"; numbered page buttons with ellipsis not yet built | Implemented (simplified) | Simplification: page-number buttons deferred; prev/next + page count covers the same navigation need |
| Detail drawer | Slide-in panel on row click/Enter, with avatar/initials fallback | Slide-in panel on row click/Enter, fetches employee detail + leave balances + leave requests live | Implemented | Enhancement: leave data folded directly into the same drawer instead of a separate Leave MI page (see below) |
| Status filter | Exact Dataverse option-set match (`121910000`=Active), not substring | `Employee.status` is a plain string column; the staff list endpoint does not yet filter by status (Gate 3 sync always marks synced employees `"Active"`) | Deferred — no bug carried forward since only active employees exist in the data today, but an explicit status filter should be added before non-active employees can appear | — |
| Duplicate/bench handling | Client-side dedupe of duplicate current-assignment rows and stale "Internal Bench" suppression (defense-in-depth over a known backend data issue) | Not needed: Gate 3's `upsert_employee_client_assignment`/`close_stale_assignments_for_employee` fix this at the source (idempotent upserts, closed-not-duplicated history) | Implemented (root cause fixed) | Enhancement: root-cause fix in Gate 3 sync instead of a UI patch — see `tests/integration/test_sync.py` |

## Leave (balances + requests) — rebuilt from "Leave MI" evidence

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Leave balances | Employee Balances table with paging/sort/filter, preserves source units | Shown per-employee inside the Assigned Staff detail drawer (`GET /api/v1/staff/{id}/leave-balances`), units preserved | Implemented (folded into staff detail) | Intentional restructuring: the legacy Leave MI was a separate cross-employee reporting page; P0 scope covers per-employee balance/request viewing (FLOW.md §8 P0-7/8's literal requirement), not a cross-employee KPI dashboard. Revisit as a dedicated page if business wants the MI/reporting view back |
| Leave requests/history | Recent Requests table with paging/sort/filter | Shown per-employee inside the same detail drawer (`GET /api/v1/staff/{id}/leave-requests`) | Implemented (folded into staff detail) | Same restructuring as above |
| KPIs/breakdowns/charts | Present in legacy Leave MI | Not built | Deferred — cross-employee reporting/analytics is beyond the literal P0 leave-viewing requirement | — |
| Admin "view as" a client | **Anti-pattern**: `?dtClient=<guid>` query string + `localStorage` | Server-side audited `view_as_sessions` (`POST`/`DELETE /api/v1/admin/view-as`, Gate 2); no client-controllable scope; frontend UI for admins to trigger it is Gate 5 | Backend implemented; frontend admin UI pending Gate 5 | Required fix — FLOW.md §5 explicitly forbids the legacy pattern |

## Admin

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Client selector / view-as | Evidence limited (see Leave anti-pattern above); Admin web template source not exported in this clone | Server-side audited view-as (`POST`/`DELETE /api/v1/admin/view-as`) | Backend implemented (Gate 2); no frontend trigger UI yet — `/admin` page covers relationships/audit/sync, not view-as | — |
| Relationship management | Evidence via table-permissions only (`ds_clientuserassignment`, `ds_portalroleassignment`) | `/admin` page: grant form (user/client/type) + relationship table with per-row revoke; `CLIENT_USER`/`CLIENT_MANAGER`/`DIJI_CS` supported | Implemented | Team-scoped manager-employee assignment and BP assignment management exist on the backend (`POST`/`PATCH /api/v1/admin/manager-employee-assignments`, `.../employee-bp-assignments`, same-client validated) but have no dedicated frontend form yet — only the user-client relationship grant/revoke has a UI |
| Sync status | Not observed in legacy evidence | `/admin` page: read-only sync-run history table (status/mode/correlation ID) | Implemented (read-only; triggering a new sync from the UI is deferred — no live BambooHR credentials to run against yet) | — |
| Audit history | Not observed in legacy evidence | `/admin` page: audit-event history table (actor action/target/timestamp) | Implemented | New capability — legacy had no equivalent surfaced to admins |

## Sign-in

- **Legacy evidence**: Power Pages built-in Entra federated login (not a custom screen).
- **New implementation**: `apps/web/lib/msal.ts`, `components/AuthProvider.tsx`, `AuthGate.tsx`, `AuthGateConfigured.tsx`, `SignInButton.tsx` — real MSAL.js wiring (`@azure/msal-browser`/`@azure/msal-react`), fails closed with an explicit "sign-in is not configured" notice when no Entra app registration env vars are present, never a mock/bypassed signed-in state.
- **Status**: Code complete; **cannot be exercised end-to-end** without a real Microsoft Entra app registration (FLOW.md §17 external prerequisite, not yet available). This is the single blocker preventing a full browser click-through of any protected page — recorded in `docs/DELIVERY_STATUS.md`.

## Access Denied / Page Not Found

- **Legacy evidence**: `web-pages/access-denied`, `web-pages/page-not-found` (both have exported `.copy.html`/`.custom_css.css`/`.custom_javascript.js`, not yet read in detail).
- **New implementation**: `apps/web/app/not-found.tsx` (branded 404). A dedicated Access Denied page was not built separately — 401/403 responses currently render as an inline branded error message within the page that made the failing call (Dashboard/Assigned Staff), which covers the same user-facing need (FLOW.md §8 P0-9) without a separate route; revisit as a dedicated `/access-denied` route if a case arises where redirecting there is clearer than an inline message.
- **Status**: Implemented (404); 401/403 covered inline rather than as a separate route.

## Deferred screens (not in P0 — see plan's page-parity matrix for full rationale)

- **Profile** — no dedicated FLOW.md P0 capability; `/me` + header cover the "who am I" need.
- **Search** — cross-portal search, convenience feature, not core workflow.
- **Calendar** — Sri Lanka public-holiday calendar via an external Power Automate flow (hardcoded invoke URL in legacy JS — needs a real re-plumbing decision, not a copy).
- **Certifications** — employee certification tracking; real functionality, not confirmed unused, needs business confirmation.
- **Shift Times** — work-pattern/shift-coverage table; same status as Certifications.
- **FAQs** — static searchable FAQ accordion.
- **Resources** — searchable document/link library.

None of these are marked "confirmed unused." They are carried in `docs/DELIVERY_STATUS.md` as explicit deferrals pending business approval, not silently dropped.
