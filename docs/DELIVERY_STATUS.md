# Delivery Status

Honest, current-as-of-last-commit status per FLOW.md §18/§19. This is the local Dev release candidate — no Azure resources, ACR, or App Services have been touched, per explicit instruction.

## Completed and tested

**Gate 0 — Discovery**: Legacy Power Pages portal and legacy FastAPI/BambooHR sync service inspected; findings in `docs/REPOSITORY_INVENTORY.md` and `docs/UI_PARITY.md`.

**Gate 1 — Foundation**: FastAPI skeleton, fail-closed typed settings, SQLAlchemy 2.x models implementing the lean launch schema (15 tables, revised down from FLOW.md's original 18 — FLOW.md §6 documents the revision), one Alembic migration (`d85362a3e05a`) verified upgrade/downgrade/upgrade from a clean database, idempotent synthetic seed data, `/health/live` + `/health/ready`, Next.js app shell with legacy branding tokens ported verbatim.

**Gate 2 — Identity and authorization**: Entra JWT validation (issuer/audience/signature/expiry/oid, fail-closed on any failure, unit-tested against a locally generated key pair), user provisioning/preassignment-activation policy, centralized scope-calculation service, full FLOW.md §13 authorization matrix (all 15 cases). A dev-only `X-Dev-User-Email` bypass (`app/core/dev_auth.py`), gated by a literal `ENVIRONMENT=dev` check on the server's own config, makes every seeded role locally testable without a real Entra tenant — 11 backend + 5 frontend tests prove it cannot activate outside `dev`.

**Gate 3 — BambooHR sync**: HTTP client (Basic auth, cursor pagination, retry/backoff, tested against `httpx.MockTransport`); alias/label/normalized field matching and the legacy "safe client resolution"/"never overwrite valid value with blank" rules ported as pure, tested functions; idempotent repository upserts for clients/employees/employee-client-assignments (history preserved via status, never hard-deleted)/leave types/balances/requests; sync orchestrator with dry-run (flush-then-rollback) vs. live (commit) modes and structured `SyncRun.step_results`. Fixture-based tests prove repeated-sync idempotency and that a flagged fetch failure never closes a valid existing assignment. Seed script rewritten to be fully idempotent (get-or-create by natural key), verified by running it twice and by an automated test. **The fetch-and-normalize glue is now wired end-to-end** (`app/integrations/bamboo/source.py`, `scripts/live_bamboo_sync.py`) and has been run against the real BambooHR tenant — see "Live BambooHR sync" below and `docs/BAMBOO_MAPPING.md`.

**Gate 4 — Portal (backend + frontend)**: `GET /api/v1/{me,dashboard,staff,staff/{id},staff/{id}/leave-balances,staff/{id}/leave-requests}`, all server-scope-enforced, `staff` additionally supports `q`/`limit`/`offset` with `X-Total-Count`. Next.js pages: Dashboard (multi-slide hero carousel, news grid, loading/empty/error/session-expired states), Assigned Staff (search/role-filter/client-filter-admin-only/sort/pagination/detail-drawer with live leave data, loading/error/session-expired states, responsive via `overflow-x-auto` + flex-wrap). Branded 404 page. Real MSAL.js sign-in wiring plus the dev identity selector for local testing.

**Gate 5 — Administration**: full CRUD/lifecycle for user-client relationships (grant idempotent, revoke-not-delete), team-member assignment (same-client validated), Diji BP assignment, portal preassignments (create/approve/reject), portal announcements (create/update/delete, feeding the public dashboard), audited view-as (mandatory reason), audit-event history, sync-run history — all as real backend endpoints with a working `/admin` frontend page covering every one of them except triggering a new sync run (no BambooHR credentials to trigger against).

**Gate 6 — Tests, builds, local packaging, handover**: see verification results below. `apps/api/Dockerfile` + `apps/web/Dockerfile` + root `docker-compose.yml` written (local-only, no registry references) — **not build-verified**, no Docker daemon available in this development environment; `docker-compose.yml` syntax validated with `yaml.safe_load`.

## Verification results (this session)

**Backend** (`cd apps/api && .venv/Scripts/python.exe -m pytest -q`): **107 passed**, 0 failed. `ruff check app`: clean.

**Frontend** (`cd apps/web`):
- `npm test` (vitest): **15 passed**, 0 failed.
- `npm run lint` (eslint): clean.
- `npm run typecheck` (`tsc --noEmit`): clean.
- `npm run build` (`next build`, production, Turbopack): succeeds — routes `/`, `/staff`, `/admin`, `/_not-found`.

**Database**: Alembic `upgrade head` → `downgrade base` → `upgrade head` re-verified against a clean SQLite database this session. Revision: `d6af09e342e6` ("add employee manager_name and manager_email", on top of `d85362a3e05a`). Seed idempotency re-verified (`tests/test_seed.py` + manual double-run).

## Live BambooHR sync (real tenant, read-only against BambooHR)

Real Entra SSO is now wired and working end-to-end (see prior session's SSO
report). This session additionally ran a controlled, read-only BambooHR
sync into a **separate** gitignored database, `apps/api/data/dev-live.db`
— the synthetic role-testing database (`apps/api/dev.db`) was never
touched and remains available for authorization-matrix testing.

- Connectivity check: OK — BambooHR directory returned 318 employee records.
- Dry run (no SQL writes) validated first; a real gap was found and fixed during validation (see below) before any write.
- Live run 1: 489 employees, 125 clients, 330 employee-client assignments, 9 leave types, 662 leave balance snapshots, 1,889 leave requests, `SyncRun` status `SUCCESS`.
- Live run 2 (idempotency proof): identical counts, `created: 0` / `updated: <same counts>` for every stage; direct row-count and duplicate-key queries confirm zero duplicate employees, clients, assignments, or leave requests.
- A real bug was found and fixed during the dry run: department-fallback client matching only checked already-persisted clients, so on a cold-start run it couldn't match a client that was only just discovered via another employee's Client Details row in the same run. Fixed with a two-pass resolution in `app/integrations/bamboo/source.py`; re-running the dry run resolved both previously-unmatched department values with no wrong-client placements.
- Full sanitized field-by-field mapping: `docs/BAMBOO_MAPPING.md`. No BambooHR credential value appears anywhere in code, docs, or this file — only `apps/api/.env` (gitignored) holds `BAMBOO_COMPANY_DOMAIN`/`BAMBOO_API_KEY`.
- Authorization boundary verified: the sync writes only to `clients`/`employees`/`employee_client_assignments`/`leave_types`/`leave_balance_snapshots`/`leave_requests`/`sync_runs` — it never creates a `UserClientAssignment`, `EmployeeBPAssignment`, `PortalPreassignment`, or sets `is_portal_admin`. Manager name/email from BambooHR are stored as informational fields on `employees` only (migration `d6af09e342e6`) and grant no access.
- Server-side authorization re-verified against the real dataset: a temporary single-client test identity was created, confirmed to see only its own client's employees/leave data via the API, confirmed 404 (not data) on a real out-of-scope employee id, then deleted — `dev-live.db` now contains only genuine BambooHR-derived data plus 2 `sync_runs` audit rows.

**Local integrated run**: both servers started together this session (`uvicorn app.main:app` on :8000 with `ENVIRONMENT=dev`, `next start` on :3000 pointed at it via `NEXT_PUBLIC_API_BASE_URL`). `apps/api/scripts/smoke_test.py` run against the live pair: **21/21 checks passed**, covering unauthenticated 401, every one of the 9 seeded identities' correct scope, admin 403/200 split, cross-employee 404 isolation on detail and leave endpoints, dashboard, and leave data. Two real bugs were found and fixed during this live run (see below) that the mocked test suite alone had not caught.

**Bugs found and fixed via the live integrated run** (documented for transparency, not swept under the rug):
1. The dev-identity list's relationship summary never checked `EmployeeBPAssignment`, so Diji BP users incorrectly showed "No active relationship" in the selector (cosmetic, dev-tooling only — never affected actual authorization, which was already correctly tested).
2. Em-dash characters in `seed_dev.py`'s display-name strings round-tripped through Windows' default console/locale encoding as mojibake when read back via the API. Fixed by using plain hyphens; the idempotent seed design meant re-running it corrected the already-seeded rows in place without needing a database reset.

## Known gaps / carried forward

- `POST /api/v1/admin/sync-runs` (triggering a live sync via the API) is still not implemented — the live sync is run via `scripts/live_bamboo_sync.py` (CLI) this session, not through the admin UI. `GET /api/v1/admin/sync-runs` (read-only history) is implemented and has a frontend view, and now shows real sync run history from `dev-live.db`.
- `supervisorEId`-derived Diji BP candidate proposals are not fetched by the live sync (matches the legacy system's own current scope — never wired into its bulk sync either, for the same per-employee API-call-volume reason). See `docs/BAMBOO_MAPPING.md`.
- The Leave (US) balance field group (parent field `4608`) is not synced — no evidence this tenant uses it.
- No dedicated `/access-denied` route; 401/403 responses render as an inline branded error or the distinct `SessionExpired` state within the calling page.
- `Employee.status` filtering isn't enforced by the staff list endpoint yet — the live sync does write real `"Terminated"`/inactive statuses now (unlike the earlier synthetic-only seed), so this should be prioritized before non-active employees are shown to non-admin users.
- Docker images/`docker-compose.yml` are written but not build-verified (no Docker daemon in this environment).

## Deferred with explicit rationale (not silently dropped) — per this session's instructions

- **Profile** — no dedicated FLOW.md P0 capability.
- **Search** — convenience feature, not core workflow.
- **Calendar** — depends on an external Power Automate flow with a hardcoded invoke URL in the legacy JS; needs a real re-plumbing decision.
- **Certifications**, **Shift Times** — real functionality, need a business call on whether still required.
- **FAQs**, **Resources** — static/document-library content, low complexity to add later if approved.
- **Azure/ACR/App Service deployment** — explicitly out of scope for this pass; see Prerequisites below.

## Blockers requiring external/IT input

1. ~~No Microsoft Entra app registration exists yet~~ — **resolved**: a real Dev-tenant Entra app registration is configured and real SSO sign-in works end-to-end (see prior session's SSO report). Dev identity selector remains available for role-matrix testing and is structurally impossible to enable outside `ENVIRONMENT=dev`.
2. **No Docker daemon available in this development environment** — both Dockerfiles and the compose file are written and reviewed but not build-verified.
3. ~~No live BambooHR credentials~~ — **resolved**: a real, read-only live sync has run twice against the actual BambooHR tenant into `apps/api/data/dev-live.db` (see "Live BambooHR sync" above). The Portal Admin bootstrap for `dev-live.db` is the one remaining manual step — see the final report for the exact command.
4. Azure SQL server/database provisioning, ACR access, App Service naming confirmation, Graph server-side credential, and DNS/monitoring setup — none of these have been requested or confirmed yet (FLOW.md §17's list); local development has not been blocked on any of them, and none were touched this session per explicit instruction.
5. Legacy Power Pages tabs with no exported markup (Leave, Calendar, Certifications, ShiftTimes, FAQs, Resources) — only JS/CSS evidence exists in the cloned repo; full pixel-level parity for any eventually approved for rebuild would need either live portal access or the missing `.source.html` exports.

## Exact prerequisites for UAT/Azure deployment (not started)

1. A dev/UAT-tenant Entra app registration: one SPA registration (frontend, redirect URI, exposes no secret) and one API registration (backend audience/scope) — confirm tenant ID, client IDs, and scope string, then set `ENTRA_*`/`NEXT_PUBLIC_ENTRA_*` env vars per FLOW.md §9.
2. An environment with a Docker daemon to build and smoke-test both images before they're ever pushed anywhere.
3. Azure SQL server/database provisioned for Dev (and later UAT/Prod), with a confirmed connection string/managed-identity path — `DATABASE_URL` must not be SQLite outside dev/test (already enforced fail-closed in code).
4. Confirmed ACR name and push permission (image is never pushed from this pass).
5. Confirmed App Service/Container Apps hosting decision and naming convention for `app-dt-customer-portal-{api,web}-{dev,uat,prod}`.
6. ~~BambooHR non-production credentials~~ — **resolved**: a real, read-only reconciliation pass has run against the live tenant this session (see "Live BambooHR sync" above, `docs/BAMBOO_MAPPING.md`, `docs/DATA_MIGRATION_RECONCILIATION.md`).
7. Only after 1–6: apply the Alembic revision to the real Azure SQL Dev database, deploy the built images, and run the smoke tests in `docs/DEPLOYMENT_RUNBOOK.md` against the live Dev environment — still not UAT/Prod, and still not a cutover (FLOW.md §16 remains untouched).
