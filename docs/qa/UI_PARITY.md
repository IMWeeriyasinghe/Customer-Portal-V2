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
| Hero carousel | `ds_portalannouncement` rows with `ds_displayarea=Hero`, active/date-windowed, auto-fallback to a welcome slide when none active | Multiple active Hero rows supported with dot navigation (click to switch slide); same welcome fallback when none active; `apps/web/components/DashboardView.tsx` + `GET /api/v1/dashboard` | Implemented | Simplification: manual dot navigation only, no auto-rotation timer or prev/next arrows (legacy had both) — revisit if business wants auto-advance |
| News feed | MSN-style masonry grid, `ds_displayarea=News`, date-windowed, "View all" link, right-rail "Latest" list capped at 8 | Responsive card grid of active News rows, same date-window/active filtering server-side | Implemented (simplified) | Simplification: plain responsive grid instead of the MSN masonry/feature-card sizing and right-rail; content and filtering parity preserved, visual treatment simplified for the P0 slice |
| Data source | Dataverse `ds_portalannouncement` | `portal_announcements` table, full admin CRUD (`/admin` page + `POST`/`PATCH`/`DELETE /api/v1/admin/announcements`) feeding directly into the public read path | Implemented | Table added to the launch schema specifically to preserve this capability |
| Empty/loading/error/session-expired states | Not observed in legacy JS beyond the welcome fallback | Explicit loading, empty-news, API-error, and distinct session-expired (401) states in `DashboardView` (`components/AuthErrorState.tsx`) | Implemented | Enhancement: session-expired is a distinct, actionable state rather than a generic error message |

## Assigned Staff

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Data fields | Name, role/job title, client (admin), division, email, phone, DOB, hire date, BP name, manager name/email, work pattern, public holiday calendar, avatar/initials | Name, job title, client, work pattern, public holiday calendar, manager name/email all populated from the real BambooHR sync (`app/integrations/bamboo/source.py`, live-verified against the real tenant); photo/DOB/division not sourced from Bamboo in this tenant's configuration | Implemented (every field this tenant's data provides) | — |
| Search | Global client-side text search across name/role/client/division/email (admin) or name/role/email (non-admin) | Client-side search over a server-scoped result set (the API only ever returns the caller's visible employees, so search can't discover anything out of scope) | Implemented | Enhancement: security boundary is server-side scope, matching FLOW.md §4 rule 7 — search itself stays client-side over already-authorized data, same responsiveness as legacy |
| Filters | Cascading role dropdown + client dropdown (admin only) | Role dropdown (everyone) + client dropdown, now shown to **any** user (not just admins) whose own visible data spans more than one client (e.g. a Diji CS with 2+ client relationships) | Implemented | Deliberate enhancement over the legacy admin-only restriction — the underlying authorization model already supports non-admin multi-client visibility (Diji CS), so the UI now reflects that rather than artificially hiding client context from a role that legitimately has it |
| Sort | Sortable by name/role/client, no default selection (stable fallback order = name A–Z) | Same: clickable column headers, ascending/descending toggle, stable name-A–Z fallback when nothing selected | Implemented | — |
| Pagination | Page-size selector, prev/next, numbered buttons with ellipsis | Page-size selector + prev/next + "Page X of Y"; numbered page buttons with ellipsis not yet built | Implemented (simplified) | Simplification: page-number buttons deferred; prev/next + page count covers the same navigation need |
| Detail drawer | Slide-in panel on row click/Enter, with avatar/initials fallback | Slide-in panel on row click/Enter, fetches employee detail + leave balances + leave requests live; shows every authorized client relationship (`client_relationships[]`) when an employee is assigned to more than one client, and an explicit "Internal Bench" badge when applicable | Implemented | Enhancement: leave data folded directly into the same drawer instead of a separate Leave MI page (see below); multi-client display restores a legacy admin-drawer capability (client select) this Gate's initial build had narrowed to a single field |
| Session expired | Not observed in legacy JS | Distinct "your session has expired, sign in again" state on a 401 from any in-flight request, not just the initial load (`components/AuthErrorState.tsx`) | Implemented | Enhancement over legacy — no equivalent surfaced state found in legacy JS |
| Responsive layout | Legacy CSS includes explicit mobile breakpoints for the staff table/drawer | Table wrapped in `overflow-x-auto`; filter controls wrap (`flex-wrap`) on narrow viewports; detail drawer is a full-height slide-in panel that works at any width | Implemented | — |
| Status filter | Exact Dataverse option-set match (`121910000`=Active), not substring | `Employee.status` is a plain string column; the staff list endpoint does not filter by it. Non-admin scope is already safe (the sync only ever creates a `CURRENT` client assignment for an active employee, so an inactive employee is never in a non-admin's visible set regardless of this filter). A Portal Admin's unfiltered view can show inactive/`"Terminated"` employees, now that the real sync writes real statuses | Known gap (Portal Admin only) — see `docs/releases/DELIVERY_STATUS.md` | — |
| Duplicate/bench handling | Client-side dedupe of duplicate current-assignment rows and stale "Internal Bench" suppression (defense-in-depth over a known backend data issue) | Not needed: Gate 3's `upsert_employee_client_assignment`/`close_stale_assignments_for_employee` fix this at the source (idempotent upserts, closed-not-duplicated history) | Implemented (root cause fixed) | Enhancement: root-cause fix in Gate 3 sync instead of a UI patch — see `tests/integration/test_sync.py` |

## Leave (balances + requests) — rebuilt from "Leave MI" evidence

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Leave balances | Employee Balances table with paging/sort/filter, preserves source units | Shown per-employee inside the Assigned Staff detail drawer (`GET /api/v1/staff/{id}/leave-balances`), units preserved | Implemented (folded into staff detail) | Intentional restructuring: the legacy Leave MI was a separate cross-employee reporting page; P0 scope covers per-employee balance/request viewing (FLOW.md §8 P0-7/8's literal requirement), not a cross-employee KPI dashboard. Revisit as a dedicated page if business wants the MI/reporting view back |
| Leave requests/history | Recent Requests table with paging/sort/filter | Shown per-employee inside the same detail drawer (`GET /api/v1/staff/{id}/leave-requests`) | Implemented (folded into staff detail) | Same restructuring as above |
| KPIs/breakdowns/charts | Present in legacy Leave MI | Not built | Deferred — cross-employee reporting/analytics is beyond the literal P0 leave-viewing requirement | — |
| Admin "view as" a client | **Anti-pattern**: `?dtClient=<guid>` query string + `localStorage` | Server-side audited `view_as_sessions` (`POST`/`DELETE /api/v1/admin/view-as`), with a mandatory-reason form in the `/admin` page's "Audited view-as" section | Implemented (backend + frontend) | Required fix — FLOW.md §5 explicitly forbids the legacy pattern |

## Admin

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Client selector / view-as | Evidence limited (see Leave anti-pattern above); Admin web template source not exported in this clone | Server-side audited view-as with a mandatory-reason form on `/admin` (`POST`/`DELETE /api/v1/admin/view-as`) | Implemented | Required fix — server-side audited session replaces the legacy query-string/localStorage anti-pattern entirely |
| Relationship management | Evidence via table-permissions only (`ds_clientuserassignment`, `ds_portalroleassignment`) | `/admin` page: grant form (user/client/type, with `CLIENT_WIDE`/`TEAM_SCOPED` scope selector for `CLIENT_MANAGER`) + relationship table with per-row revoke | Implemented | — |
| Team-member assignment | Not observed in legacy evidence (Client Details table implied team structure, not a management UI) | `/admin` page: add-team-member form (team-scoped manager relationship + employee), rejected client-side/server-side if not the same client | Implemented | New capability — legacy had no equivalent management UI found |
| Diji BP assignment | Not observed in legacy evidence | `/admin` page: grant form (user + employee) | Implemented | New capability |
| Portal preassignments | Not observed in legacy evidence | `/admin` page: create form + list with Approve/Reject actions | Implemented | New capability |
| Sync status + trigger | Not observed in legacy evidence | `/admin` page: read-only sync-run history table (status/mode/correlation ID/step-result counts) plus a "Run sync now" control (dry-run toggle, confirmation prompt) that calls `POST /api/v1/admin/sync-runs` and shows the resulting created/updated/skipped counts inline | Implemented | New capability — legacy had no equivalent surfaced to admins; the manual trigger was completed once real BambooHR credentials became available |
| Audit history | Not observed in legacy evidence | `/admin` page: audit-event history table (actor action/target/timestamp) | Implemented | New capability — legacy had no equivalent surfaced to admins |
| User management | Not observed in legacy evidence beyond the Contact `ds_isportaladmin` flag | `/admin` page: searchable user table, expandable per-user detail (relationships + Diji BP assignments), activate/deactivate with confirmation and audit trail | Implemented | New capability |

## Sign-in

- **Legacy evidence**: Power Pages built-in Entra federated login (not a custom screen).
- **New implementation**: `apps/web/lib/msal.ts`, `components/AuthProvider.tsx`, `AuthGate.tsx`, `SignInButton.tsx` — real MSAL.js wiring (`@azure/msal-browser`), fails closed with an explicit "sign-in is not configured" notice when no Entra app registration env vars are present, never a mock/bypassed signed-in state.
- **Local dev-only alternative**: `components/DevIdentitySelector.tsx` + `DevModeBanner.tsx` — a clearly-marked "DEV MODE" identity picker, only ever rendered when the backend's own `GET /api/v1/config` reports `dev_auth_enabled=true` (impossible outside an `ENVIRONMENT=dev` deployment — see `docs/architecture/AUTHORIZATION_MATRIX.md`). This is how every seeded role was exercised end-to-end in this environment (`apps/api/scripts/smoke_test.py`).
- **Status**: Real Entra sign-in now works end-to-end against the real Dev-tenant app registration — verified with a real Portal Admin account (`madushanka.weeriyasinghe@dijitalteam.com`) signing in through the actual Microsoft login page. Getting here required two rounds of real-world fixes not visible from documentation alone: real Microsoft v2 tokens for this API carry the bare client-id GUID as `aud` (not just the `api://<guid>` form), tokens for this tenant can carry either the v1 (`sts.windows.net`) or v2 (`login.microsoftonline.com`) issuer, and the frontend's MSAL initialization needed a true module-level singleton to survive React Strict Mode's double-effect-invocation cleanly. The dev identity selector remains available for local role-matrix and Playwright testing (`apps/web/e2e/role_visibility.spec.ts`), since it's the only way to exercise every seeded role without needing 9 separate real Entra accounts — recorded in `docs/releases/DELIVERY_STATUS.md`.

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

None of these are marked "confirmed unused." They are carried in `docs/releases/DELIVERY_STATUS.md` as explicit deferrals pending business approval, not silently dropped.
