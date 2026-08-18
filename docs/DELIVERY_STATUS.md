# Delivery Status

Honest, current-as-of-last-commit status per FLOW.md §18/§19. This is the local Dev release candidate — no Azure resources, ACR, or App Services have been touched, per explicit instruction.

## Completed and tested

**Gate 0 — Discovery**: Legacy Power Pages portal and legacy FastAPI/BambooHR sync service inspected; findings in `docs/REPOSITORY_INVENTORY.md` and `docs/UI_PARITY.md`.

**Gate 1 — Foundation**: FastAPI skeleton, fail-closed typed settings, SQLAlchemy 2.x models implementing the lean launch schema (15 tables, revised down from FLOW.md's original 18 — FLOW.md §6 documents the revision), one Alembic migration (`d85362a3e05a`) verified upgrade/downgrade/upgrade from a clean database, idempotent synthetic seed data, `/health/live` + `/health/ready`, Next.js app shell with legacy branding tokens ported verbatim.

**Gate 2 — Identity and authorization**: Entra JWT validation (issuer/audience/signature/expiry/oid, fail-closed on any failure, unit-tested against a locally generated key pair), user provisioning/preassignment-activation policy, centralized scope-calculation service, full FLOW.md §13 authorization matrix (all 15 cases). A dev-only `X-Dev-User-Email` bypass (`app/core/dev_auth.py`), gated by a literal `ENVIRONMENT=dev` check on the server's own config, makes every seeded role locally testable without a real Entra tenant — 11 backend + 5 frontend tests prove it cannot activate outside `dev`.

**Gate 3 — BambooHR sync**: HTTP client (Basic auth, cursor pagination, retry/backoff, tested against `httpx.MockTransport`); alias/label/normalized field matching and the legacy "safe client resolution"/"never overwrite valid value with blank" rules ported as pure, tested functions; idempotent repository upserts for clients/employees/employee-client-assignments (history preserved via status, never hard-deleted)/leave types/balances/requests; sync orchestrator with dry-run (flush-then-rollback) vs. live (commit) modes and structured `SyncRun.step_results`. Fixture-based tests prove repeated-sync idempotency and that a flagged fetch failure never closes a valid existing assignment. Seed script rewritten to be fully idempotent (get-or-create by natural key), verified by running it twice and by an automated test.

**Gate 4 — Portal (backend + frontend)**: `GET /api/v1/{me,dashboard,staff,staff/{id},staff/{id}/leave-balances,staff/{id}/leave-requests}`, all server-scope-enforced, `staff` additionally supports `q`/`limit`/`offset` with `X-Total-Count`. Next.js pages: Dashboard (multi-slide hero carousel, news grid, loading/empty/error/session-expired states), Assigned Staff (search/role-filter/client-filter-admin-only/sort/pagination/detail-drawer with live leave data, loading/error/session-expired states, responsive via `overflow-x-auto` + flex-wrap). Branded 404 page. Real MSAL.js sign-in wiring plus the dev identity selector for local testing.

**Gate 5 — Administration**: full CRUD/lifecycle for user-client relationships (grant idempotent, revoke-not-delete), team-member assignment (same-client validated), Diji BP assignment, portal preassignments (create/approve/reject), portal announcements (create/update/delete, feeding the public dashboard), audited view-as (mandatory reason), audit-event history, sync-run history — all as real backend endpoints with a working `/admin` frontend page covering every one of them except triggering a new sync run (no BambooHR credentials to trigger against).

**Gate 6 — Tests, builds, local packaging, handover**: see verification results below. `apps/api/Dockerfile` + `apps/web/Dockerfile` + root `docker-compose.yml` written (local-only, no registry references) — **not build-verified**, no Docker daemon available in this development environment; `docker-compose.yml` syntax validated with `yaml.safe_load`.

## Verification results (this session)

**Backend** (`cd apps/api && .venv/Scripts/python.exe -m pytest -q`): **82 passed**, 0 failed. `ruff check app`: clean.

**Frontend** (`cd apps/web`):
- `npm test` (vitest): **15 passed**, 0 failed.
- `npm run lint` (eslint): clean.
- `npm run typecheck` (`tsc --noEmit`): clean.
- `npm run build` (`next build`, production, Turbopack): succeeds — routes `/`, `/staff`, `/admin`, `/_not-found`.

**Database**: Alembic `upgrade head` → `downgrade base` → `upgrade head` re-verified against a clean SQLite database this session. Revision: `d85362a3e05a` ("initial lean launch schema"). Seed idempotency re-verified (`tests/test_seed.py` + manual double-run).

**Local integrated run**: both servers started together this session (`uvicorn app.main:app` on :8000 with `ENVIRONMENT=dev`, `next start` on :3000 pointed at it via `NEXT_PUBLIC_API_BASE_URL`). `apps/api/scripts/smoke_test.py` run against the live pair: **21/21 checks passed**, covering unauthenticated 401, every one of the 9 seeded identities' correct scope, admin 403/200 split, cross-employee 404 isolation on detail and leave endpoints, dashboard, and leave data. Two real bugs were found and fixed during this live run (see below) that the mocked test suite alone had not caught.

**Bugs found and fixed via the live integrated run** (documented for transparency, not swept under the rug):
1. The dev-identity list's relationship summary never checked `EmployeeBPAssignment`, so Diji BP users incorrectly showed "No active relationship" in the selector (cosmetic, dev-tooling only — never affected actual authorization, which was already correctly tested).
2. Em-dash characters in `seed_dev.py`'s display-name strings round-tripped through Windows' default console/locale encoding as mojibake when read back via the API. Fixed by using plain hyphens; the idempotent seed design meant re-running it corrected the already-seeded rows in place without needing a database reset.

## Known gaps / carried forward

- The BambooHR-fetch-to-normalized-row glue (calling `BambooHRClient` and mapping raw API responses into the row shapes the sync stages consume) is not wired end-to-end — only fixture-row-driven sync is exercised. The client, normalizers, safe-resolution rules, repositories, and orchestrator underneath are all real and tested; see `app/services/sync/stages.py`'s module docstring and `docs/DATA_MIGRATION_RECONCILIATION.md`.
- `POST /api/v1/admin/sync-runs` (triggering a live sync via the API) is not implemented — no BambooHR credentials to trigger against yet. `GET /api/v1/admin/sync-runs` (read-only history) is implemented and has a frontend view.
- Assigned Staff's extended fields (phone, DOB, hire date, BP name, manager name/email) exist on the `Employee` model but aren't populated by the sync glue gap above; the seed data does include DOB/hire-date/work-pattern for demonstration purposes.
- No dedicated `/access-denied` route; 401/403 responses render as an inline branded error or the distinct `SessionExpired` state within the calling page.
- `Employee.status` filtering isn't enforced by the staff list endpoint yet — harmless today since Gate 3 sync only ever writes `"Active"`, but should be added before non-active employees can appear.
- Docker images/`docker-compose.yml` are written but not build-verified (no Docker daemon in this environment).

## Deferred with explicit rationale (not silently dropped) — per this session's instructions

- **Profile** — no dedicated FLOW.md P0 capability.
- **Search** — convenience feature, not core workflow.
- **Calendar** — depends on an external Power Automate flow with a hardcoded invoke URL in the legacy JS; needs a real re-plumbing decision.
- **Certifications**, **Shift Times** — real functionality, need a business call on whether still required.
- **FAQs**, **Resources** — static/document-library content, low complexity to add later if approved.
- **Azure/ACR/App Service deployment** — explicitly out of scope for this pass; see Prerequisites below.

## Blockers requiring external/IT input

1. **No Microsoft Entra app registration exists yet** (FLOW.md §17). Real Entra sign-in is code-complete but cannot be exercised in a browser without one. The dev identity selector fully substitutes for this locally without weakening the production code path — backend JWT validation is independently unit-tested against a locally generated key pair.
2. **No Docker daemon available in this development environment** — both Dockerfiles and the compose file are written and reviewed but not build-verified.
3. No live BambooHR credentials — the fetch-and-normalize glue gap above can't be closed or reconciled against real data without them.
4. Azure SQL server/database provisioning, ACR access, App Service naming confirmation, Graph server-side credential, and DNS/monitoring setup — none of these have been requested or confirmed yet (FLOW.md §17's list); local development has not been blocked on any of them, and none were touched this session per explicit instruction.
5. Legacy Power Pages tabs with no exported markup (Leave, Calendar, Certifications, ShiftTimes, FAQs, Resources) — only JS/CSS evidence exists in the cloned repo; full pixel-level parity for any eventually approved for rebuild would need either live portal access or the missing `.source.html` exports.

## Exact prerequisites for UAT/Azure deployment (not started)

1. A dev/UAT-tenant Entra app registration: one SPA registration (frontend, redirect URI, exposes no secret) and one API registration (backend audience/scope) — confirm tenant ID, client IDs, and scope string, then set `ENTRA_*`/`NEXT_PUBLIC_ENTRA_*` env vars per FLOW.md §9.
2. An environment with a Docker daemon to build and smoke-test both images before they're ever pushed anywhere.
3. Azure SQL server/database provisioned for Dev (and later UAT/Prod), with a confirmed connection string/managed-identity path — `DATABASE_URL` must not be SQLite outside dev/test (already enforced fail-closed in code).
4. Confirmed ACR name and push permission (image is never pushed from this pass).
5. Confirmed App Service/Container Apps hosting decision and naming convention for `app-dt-customer-portal-{api,web}-{dev,uat,prod}`.
6. BambooHR non-production credentials, to close the fetch-and-normalize glue gap and run a real reconciliation pass (`docs/DATA_MIGRATION_RECONCILIATION.md`).
7. Only after 1–6: apply the Alembic revision to the real Azure SQL Dev database, deploy the built images, and run the smoke tests in `docs/DEPLOYMENT_RUNBOOK.md` against the live Dev environment — still not UAT/Prod, and still not a cutover (FLOW.md §16 remains untouched).
