# Delivery Status

Honest, current-as-of-last-commit status per FLOW.md §18/§19. This is the local Dev release candidate — no Azure resources, ACR, or App Services have been touched, per explicit instruction. Current head commit: see `git log --oneline -1` (this document is updated in lockstep with the numbered-sections completion pass described below).

## Completed and tested checklist

### 0. Real Entra SSO (mandatory fix, this pass)
- [x] Real Dev-tenant Entra app registration (SPA + API) wired end-to-end — sign-in redirects to Microsoft, returns a real access token.
- [x] Backend accepts both real Microsoft v2 token audience shapes (`api://<guid>` and the bare GUID) via an explicit `ENTRA_ACCEPTED_AUDIENCES` allow-list — never a wildcard.
- [x] Backend accepts both real issuer forms for the tenant (`sts.windows.net/<tenant>/` and `login.microsoftonline.com/<tenant>/v2.0`) via an explicit `ENTRA_ALLOWED_ISSUERS` allow-list.
- [x] Frontend MSAL lifecycle rewritten as a true module-level singleton (fixes a real React Strict Mode double-`handleRedirectPromise()` race that surfaced as `BrowserAuthError: timed_out`); every outcome (ok/unauthenticated/timed-out/interaction-in-progress/interactive-redirect-started/error) is classified, never collapsed into a single "session expired" message.
- [x] Email claim resolution: `preferred_username` → `email` → `upp` → `unique_name`, trimmed, lowercase `email_normalized`; a token with no usable email claim gets a structured 401 (`missing_email_claim`), never a blank-email user row.
- [x] Existing-user backfill: a user provisioned before this fix (or via a claim-shape that didn't previously resolve) gets blank fields filled in on next login, in place — never a duplicate row, never overwrites an existing non-blank value.
- [x] Real Portal Admin (`madushanka.weeriyasinghe@dijitalteam.com`) verified intact throughout — untouched by the backfill logic (every field already populated), confirmed via a live `/api/v1/me` call after every backend restart this pass.

### 1. Admin user management
- [x] User list + search (`?q=` on `GET /admin/users`, matches email or display name).
- [x] User detail (`GET /admin/users/{id}`) — client relationships (with `revoked_at`) + Diji BP assignments.
- [x] Activate/deactivate (`PATCH /admin/users/{id}/active`) — audited, self-deactivation blocked, enforced at authentication (`account_deactivated` structured 401).
- [x] Grant/revoke relationships and roles (pre-existing, reconfirmed working).
- [x] Relationship effective status — `ACTIVE`/`REVOKED` with `revoked_at` shown in the admin table and the user-detail panel.
- [x] Audit history (`GET /admin/audit-events`) — every mutation above is recorded.
- [x] Safe confirmation prompts (`window.confirm`) before every destructive action: deactivate user, revoke relationship, reject preassignment, delete announcement, trigger a live BambooHR sync.

### 2. Relationship management
- [x] Client User, Client-wide Manager, Team-scoped Manager, Diji CS (single or multiple clients), Diji BP — all grant/revoke flows working and tested.
- [x] Revoked relationships contribute nothing to scope (no separate "expired" concept exists in the schema — ACTIVE/REVOKED is the full lifecycle for a portal role relationship; this matches the original role model, which has no time-boxed grants).
- [x] Multi-client assignments: an employee assigned to 2+ clients is visible once per authorized client context, never duplicated as a canonical record, never leaks a relationship the caller isn't authorized for (fixed a real bug here — see the multi-client/Internal Bench commit).
- [x] Internal Bench restrictions: `clients.is_internal_bench` is a first-class, authorization-enforced flag (not inferred from the client name) — external roles (Client User/Client-wide Manager/Team-scoped Manager) can never see it, even via a stray relationship; internal roles (Diji CS, Portal Admin) can.

### 3. Backend authorization matrix
- [x] All 8 roles have explicit, named test coverage: Portal Admin, Diji CS, Diji BP, Client-wide Manager, Team-scoped Manager, Client User, Unassigned user, Revoked user — see `tests/authorization/test_matrix.py` (FLOW.md §13's 15 numbered cases) plus `test_multi_client_and_bench.py`'s 10 additional multi-client/Bench scenarios and `test_admin_more.py`'s admin-specific coverage.

### 4. Frontend
- [x] Dashboard: real, correctly scoped totals (`visible_client_count`/`visible_employee_count` from `/api/v1/me`) — Portal Admin sees the true total client/employee count, not the deliberately-empty scope set `compute_scope()` leaves for admin.
- [x] Assigned Staff: search, role filter, and a client selector/column that now appears for **any** user (not just admins) whose visible data spans more than one client, plus admin-only filtering by a specific client.
- [x] Employee detail: every authorized client relationship shown (`client_relationships[]`), not just one — restores a legacy admin-drawer capability (Gate 0 finding) that the initial build had narrowed.
- [x] Leave balances and leave request history — shown in the same detail drawer, scoped to the same employee.
- [x] Internal Bench clearly labeled (a distinct "Internal Bench" badge, driven by the server's `is_internal_bench` flag) in both the staff list and the detail drawer.
- [x] Loading/empty/network/authorization states: `AuthErrorState` distinguishes a genuine expired/deactivated session from an authentication configuration error, an unknown dev identity, and the API being unreachable — never a single generic "session expired" for every 401.

### 5. BambooHR administration
- [x] Manual synchronization action: `POST /admin/sync-runs` (dry-run or live), with a "Run sync now" button + dry-run toggle + confirmation prompt in the admin UI.
- [x] Synchronization history: `GET /admin/sync-runs`, with a frontend table.
- [x] Created/updated/unchanged/error counts per stage — `SyncRun.step_results`, rendered inline after a manual trigger.
- [x] Failure details without exposing credentials — `sanitize_bamboo_error()` scrubs the configured API key from any error before it reaches the `SyncRun` row, the audit log, or the API response.
- [x] Idempotency and duplicate protection — proven twice against the real tenant (see "Live BambooHR sync" below) and by `tests/integration/test_sync.py`.
- [x] Inactive/historical assignment handling — `close_stale_assignments_for_employee` closes (never deletes) a `CURRENT` assignment no longer confirmed by a sync run; a Client Details fetch failure never closes a valid existing assignment.

### 6. UI parity
- [x] `docs/UI_PARITY.md` read and (in this pass) updated to reflect that Entra SSO now works end-to-end and that the sync-trigger UI gap it recorded as deferred is now closed.
- [x] Dijital Team branding (orange/red gradient, typography, spacing), navigation, cards, tables, filters, and workflows preserved — no changes made to the visual design system this pass; all work was data-correctness, authorization, and new-capability additions layered onto the existing look.
- [x] The one deliberate deviation from the initial parity read (client selector no longer admin-only) is a stated, explicit enhancement from this pass's requirements, not an accidental drift — recorded in `docs/UI_PARITY.md`.
- [x] Legacy functionality that couldn't be verified from the available source remains recorded (Access Denied admin template not exported; Calendar/Certifications/Shift Times/FAQs/Resources still deferred pending business confirmation) — nothing was silently invented to fill those gaps.

### 7. Verification
- [x] Backend: **139 tests passing**, `ruff check app` clean.
- [x] Frontend: **33 vitest tests passing**, lint/typecheck/build clean.
- [x] Role-by-role data-isolation tests: covered at both the API layer (`test_matrix.py`, `test_multi_client_and_bench.py`) and, new this pass, the real browser layer.
- [x] End-to-end browser tests: **8 real Playwright tests** (`apps/web/e2e/role_visibility.spec.ts`) against the actual running local servers, using the dev identity selector to exercise real per-role scope enforcement through the real HTTP/browser stack. Two real bugs were found and fixed while writing these (not worked around) — see the Playwright commit: an unassociated `<label>`/`<select>` (accessibility bug) and a non-admin 403-storm that showed a raw error instead of the intended "Access denied" screen.
- [x] Migration verification: `upgrade head` → `downgrade base` → `upgrade head` re-verified this pass against a fresh disposable SQLite database (not `dev.db`/`dev-live.db`). Current head: `ba3939136e14`.
- [x] Verification against `dev-live.db`: confirmed after every backend restart this pass, without ever writing to BambooHR — dashboard/staff/leave/admin/sync-history endpoints all return real data, the real Portal Admin is unaffected, and the Internal Bench flag correctly identifies the one real "Dijital Team" client.

### 8. Documentation
- [x] `docs/DELIVERY_STATUS.md` (this file) — precise checklist, updated in this pass.
- [x] `docs/UI_PARITY.md` — updated for the SSO/sync-trigger/client-selector changes.
- [x] `docs/DEPLOYMENT_RUNBOOK.md` — updated with the synthetic-vs-live database switch commands and the Playwright e2e run instructions.
- [x] Test accounts and expected role visibility recorded below (no credentials — the dev identities are matched by email only, gated server-side to `ENVIRONMENT=dev`).
- [ ] `FLOW.md` — a "confirmed implementation decisions" addendum is still pending as the very next step after this document.

## Test accounts (synthetic database only — `apps/api/dev.db`)

These are **not** credentials — the dev identity selector matches on email alone and is structurally impossible to enable outside `ENVIRONMENT=dev` (`apps/api/app/core/dev_auth.py`). Use `apps/api/database/seed/seed_dev.py` (idempotent) to (re)create them.

| Email | Role | Expected visibility |
|---|---|---|
| `admin@dijitalteam.example` | Portal Admin | Everything — every client, every employee, Internal Bench, full admin console |
| `client.user.a@acme.example` | Client User (Acme Corp) | Acme Corp's 2 current employees only; no client selector (single client); Admin console denied |
| `manager.wide.a@acme.example` | Client-wide Manager (Acme Corp) | Same as Client User for Acme, plus manager-level relationship type |
| `manager.team.b@beta.example` | Team-scoped Manager (Beta Logistics, has a team) | Only the explicit team member(s) assigned to them |
| `manager.empty.b@beta.example` | Team-scoped Manager (Beta Logistics, empty team) | Zero employees — never falls back to the whole client |
| `cs.ab@dijitalteam.example` | Diji CS (Acme Corp + Beta Logistics) | Union of both clients' employees; client selector shown (multi-client) |
| `bp@dijitalteam.example` | Diji BP | Only their explicitly assigned employee(s), regardless of client |
| `orphan@example.com` | Authenticated, no relationship | Zero employees, zero clients — a normal fail-closed state, not an error |
| `revoked@example.com` | Revoked relationship | Zero employees — a past relationship never re-grants access |

Real Entra sign-in (Dev tenant) is separately confirmed working for a real Portal Admin (`madushanka.weeriyasinghe@dijitalteam.com`) against `apps/api/data/dev-live.db`.

## Verification results (this pass)

**Backend** (`cd apps/api && .venv/Scripts/python.exe -m pytest -q`): **139 passed**, 0 failed. `ruff check app`: clean.

**Frontend** (`cd apps/web`):
- `npm test` (vitest): **33 passed**, 0 failed.
- `npm run test:e2e` (Playwright, against the real running servers): **8 passed**, 0 failed.
- `npm run lint` (eslint): clean.
- `npm run typecheck` (`tsc --noEmit`): clean.
- `npm run build` (`next build`, production, Turbopack): succeeds — routes `/`, `/staff`, `/admin`, `/_not-found`.

**Database**: Alembic `upgrade head` → `downgrade base` → `upgrade head` re-verified this pass against a fresh disposable SQLite database. Current head: `ba3939136e14` ("add clients.is_internal_bench", on top of `d6af09e342e6` → `d85362a3e05a`).

## Live BambooHR sync (real tenant, read-only against BambooHR)

Real Entra SSO is wired and working end-to-end, including v1/v2 token-shape and issuer-form fixes made this pass. A controlled, read-only BambooHR sync has run twice into a **separate** gitignored database, `apps/api/data/dev-live.db` — the synthetic role-testing database (`apps/api/dev.db`) was never touched and remains available for authorization-matrix and Playwright testing.

- Connectivity check: OK — BambooHR directory returned 318 employee records.
- Live run: 489 employees, 125 clients, 330 employee-client assignments, 9 leave types, 662 leave balance snapshots, 1,889 leave requests, `SyncRun` status `SUCCESS`.
- Idempotency proof: a second (and, this pass, further re-triggered) run reports `created: 0` / `updated: <same counts>` for every stage; direct row-count and duplicate-key queries confirm zero duplicate employees, clients, assignments, or leave requests, across now 4 recorded `sync_runs`.
- A real cold-start bug was found and fixed during the original dry run (two-pass client discovery in `app/integrations/bamboo/source.py`) — see history for detail.
- Full sanitized field-by-field mapping: `docs/BAMBOO_MAPPING.md`. No BambooHR credential value appears anywhere in code, docs, logs, or this file — only `apps/api/.env` (gitignored) holds `BAMBOO_COMPANY_DOMAIN`/`BAMBOO_API_KEY`.
- Authorization boundary verified: the sync writes only to `clients`/`employees`/`employee_client_assignments`/`leave_types`/`leave_balance_snapshots`/`leave_requests`/`sync_runs` — it never creates a `UserClientAssignment`, `EmployeeBPAssignment`, `PortalPreassignment`, or sets `is_portal_admin`.
- Manual sync trigger now also available from the admin UI (`POST /admin/sync-runs`), not just the CLI — see section 5 above.

## Known gaps / carried forward

- `supervisorEId`-derived Diji BP candidate proposals are not fetched by the live sync (matches the legacy system's own current scope — never wired into its bulk sync either, for the same per-employee API-call-volume reason). See `docs/BAMBOO_MAPPING.md`.
- The Leave (US) balance field group (parent field `4608`) is not synced — no evidence this tenant uses it.
- No dedicated `/access-denied` route; 401/403 responses render as an inline branded error or the distinct `AuthErrorState` state within the calling page.
- `Employee.status` filtering isn't enforced by the staff list endpoint yet for a Portal Admin (non-admins are already correctly protected, since Bamboo sync only ever creates a `CURRENT` assignment for active employees) — the live sync does write real `"Terminated"`/inactive statuses now, so a Portal Admin's "Assigned Staff" view can currently show inactive employees mixed in with active ones. Should be prioritized next.
- Docker images/`docker-compose.yml` are written but not build-verified (no Docker daemon in this environment).
- Several `AdminView.tsx` form `<label>` elements share the same unassociated-label pattern the Playwright work found and fixed for the dev identity selector — not yet audited/fixed across the whole admin console.
- `Diji CS`/`Client Manager` role picker in the admin relationship-grant form doesn't yet distinguish "single vs multi-client" as a first-class concept — functionally correct (repeated grants work fine), just not a dedicated UI affordance.

## Deferred with explicit rationale (not silently dropped)

- **Profile** — no dedicated FLOW.md P0 capability.
- **Search** — convenience feature, not core workflow.
- **Calendar** — depends on an external Power Automate flow with a hardcoded invoke URL in the legacy JS; needs a real re-plumbing decision.
- **Certifications**, **Shift Times** — real functionality, need a business call on whether still required.
- **FAQs**, **Resources** — static/document-library content, low complexity to add later if approved.
- **Azure/ACR/App Service deployment** — explicitly out of scope for every pass so far; see Prerequisites below.

## Blockers requiring external/IT input

1. ~~No Microsoft Entra app registration~~ — **resolved**: real Dev-tenant SSO works end-to-end, including v1/v2 token-shape fixes.
2. **No Docker daemon available in this development environment** — both Dockerfiles and the compose file are written and reviewed but not build-verified.
3. ~~No live BambooHR credentials~~ — **resolved**: a real, read-only live sync has run against the actual BambooHR tenant, including a manual-trigger path through the admin UI.
4. Azure SQL server/database provisioning, ACR access, App Service naming confirmation, Graph server-side credential, and DNS/monitoring setup — none of these have been requested or confirmed yet (FLOW.md §17's list); local development has not been blocked on any of them, and none were touched in any pass so far, per explicit instruction.
5. Legacy Power Pages tabs with no exported markup (Leave, Calendar, Certifications, ShiftTimes, FAQs, Resources) — only JS/CSS evidence exists in the cloned repo; full pixel-level parity for any eventually approved for rebuild would need either live portal access or the missing `.source.html` exports.

## Exact prerequisites for UAT/Azure deployment (not started)

1. A dev/UAT-tenant Entra app registration: one SPA registration (frontend, redirect URI, exposes no secret) and one API registration (backend audience/scope) — confirm tenant ID, client IDs, and scope string, then set `ENTRA_*`/`NEXT_PUBLIC_ENTRA_*` env vars per FLOW.md §9. (The real Dev-tenant registration used locally is not automatically valid for UAT/Prod — those need their own.)
2. An environment with a Docker daemon to build and smoke-test both images before they're ever pushed anywhere.
3. Azure SQL server/database provisioned for Dev (and later UAT/Prod), with a confirmed connection string/managed-identity path — `DATABASE_URL` must not be SQLite outside dev/test (already enforced fail-closed in code).
4. Confirmed ACR name and push permission (image is never pushed from this pass).
5. Confirmed App Service/Container Apps hosting decision and naming convention for `app-dt-customer-portal-{api,web}-{dev,uat,prod}`.
6. ~~BambooHR non-production credentials~~ — **resolved**: a real, read-only reconciliation pass has run against the live tenant (see "Live BambooHR sync" above, `docs/BAMBOO_MAPPING.md`, `docs/DATA_MIGRATION_RECONCILIATION.md`).
7. Only after 1–6: apply the Alembic revision to the real Azure SQL Dev database, deploy the built images, and run the smoke tests in `docs/DEPLOYMENT_RUNBOOK.md` against the live Dev environment — still not UAT/Prod, and still not a cutover (FLOW.md §16 remains untouched).
