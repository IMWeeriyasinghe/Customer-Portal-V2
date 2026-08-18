# Delivery Status

Honest, current-as-of-last-commit status per FLOW.md §18/§19. This file is updated as gates progress — treat it as authoritative over any summary given elsewhere.

## Completed and tested

**Gate 0 — Discovery**: Legacy Power Pages portal and legacy FastAPI/BambooHR sync service inspected; findings in `docs/REPOSITORY_INVENTORY.md` and `docs/UI_PARITY.md`.

**Gate 1 — Foundation**: FastAPI skeleton, fail-closed typed settings, SQLAlchemy 2.x models implementing the lean launch schema (15 tables, revised down from FLOW.md's original 18 — see FLOW.md §6's revision note), first Alembic migration (upgrade/downgrade verified), synthetic seed data, `/health/live` + `/health/ready`, Next.js app shell with legacy branding tokens ported verbatim.

**Gate 2 — Identity and authorization**: Entra JWT validation (issuer/audience/signature/expiry/oid, fail-closed on any failure), user provisioning/preassignment-activation policy, centralized scope-calculation service, `GET /api/v1/me`, scoped `GET /api/v1/staff` + `/staff/{id}`, admin-only `POST`/`DELETE /api/v1/admin/view-as` with audit logging. Full FLOW.md §13 authorization matrix (all 15 cases) passing.

**Gate 3 — BambooHR sync**: HTTP client (Basic auth, cursor pagination, retry/backoff) unit-tested against `httpx.MockTransport`; alias/label/normalized field matching and the legacy "safe client resolution"/"never overwrite valid value with blank" rules ported as pure, tested functions; idempotent repository upserts for clients/employees/employee-client-assignments (history preserved via status, never hard-deleted)/leave types/balances/requests; sync orchestrator with dry-run (flush-then-rollback) vs. live (commit) modes and structured `SyncRun.step_results`. Fixture-based tests prove repeated-sync idempotency and that a flagged fetch failure never closes a valid existing assignment.

**Gate 4 — Dashboard, staff, and leave (backend + frontend)**: `GET /api/v1/dashboard`, scoped staff/leave endpoints; Next.js Dashboard (hero + news, loading/empty/error states) and Assigned Staff (search/role-filter/client-filter-admin-only/sort/pagination/detail-drawer with leave data folded in) pages. MSAL.js wired for real Entra sign-in — code-complete but not exercisable end-to-end (see Blockers). Component tests cover Assigned Staff and Dashboard behavior.

**Gate 5 — Administration**: `GET /api/v1/admin/{users,clients,relationships}`, grant/revoke `user-client-assignments` (idempotent grant, revoke-not-delete), `manager-employee-assignments` with same-client validation, `employee-bp-assignments`, `GET /api/v1/admin/audit-events` and `/sync-runs`. `/admin` frontend page: relationship grant form + table with revoke, read-only sync-run and audit-event history, access-denied for non-admins. All mutations audited.

**Gate 6 — Tests, builds, handover (this pass)**: Dockerfile for the API (not build-verified — no Docker available in this environment, see Blockers); `docs/API.md`, `docs/AUTHORIZATION_MATRIX.md`, `docs/DEPLOYMENT_RUNBOOK.md`, `docs/DATA_MIGRATION_RECONCILIATION.md` added; migration up/down re-verified; full test/lint/build re-verified.

**Test totals as of this commit**: backend 60 passed (`apps/api`, `pytest`), lint clean (`ruff check app`); frontend 7 passed (`apps/web`, `vitest`), lint clean (`eslint`), production build (`next build`) succeeds.

## Known gaps / carried forward

- The BambooHR-fetch-to-normalized-row glue (calling `BambooHRClient` and mapping raw API responses into the row shapes the sync stages consume) is not wired end-to-end — only fixture-row-driven sync is exercised. The client, normalizers, safe-resolution rules, repositories, and orchestrator underneath are all real and tested; see `app/services/sync/stages.py`'s module docstring and `docs/DATA_MIGRATION_RECONCILIATION.md`.
- `POST /api/v1/admin/sync-runs` (triggering a live sync via the API) is not implemented — no BambooHR credentials to trigger against yet. `GET /api/v1/admin/sync-runs` (read-only history) is implemented.
- Assigned Staff's extended fields (phone, DOB, hire date, BP name, manager name/email) exist on the `Employee` model but aren't populated by the sync glue gap above.
- Dashboard hero renders only the first active Hero row (no carousel rotation); Assigned Staff pagination uses prev/next + page count, not numbered buttons with ellipsis. Both are simplifications, not lost data — see `docs/UI_PARITY.md`.
- No dedicated `/access-denied` route; 401/403 responses render as an inline branded error within the calling page.
- `Employee.status` filtering isn't enforced by the staff list endpoint yet — harmless today since Gate 3 sync only ever writes `"Active"`, but should be added before non-active employees can appear.
- No admin frontend UI yet for starting/ending view-as, or for managing manager-employee-assignments/employee-bp-assignments (all three exist and are tested on the backend — only the relationship grant/revoke form was built in the frontend).
- API responses have no pagination envelope and no correlation-ID response header yet (see `docs/API.md`).

## Deferred with explicit rationale (not silently dropped)

Per the approved plan's page-parity matrix, these legacy tabs are deferred pending business approval — none are confirmed unused:

- **Profile** — no dedicated FLOW.md P0 capability.
- **Search** — convenience feature, not core workflow.
- **Calendar** — depends on an external Power Automate flow with a hardcoded invoke URL in the legacy JS; needs a real re-plumbing decision.
- **Certifications**, **Shift Times** — real functionality, need a business call on whether still required.
- **FAQs**, **Resources** — static/document-library content, low complexity to add later if approved.

## Blockers requiring external/IT input

1. **No Microsoft Entra app registration exists yet** (FLOW.md §17). The frontend's MSAL sign-in wiring is real, production-shaped code, but cannot be exercised in a browser — there is no tenant ID/client ID/API scope to configure. This is the single blocker preventing any full click-through browser test of a protected page. Backend JWT validation is independently unit-tested against a locally generated key pair, so it does not share this blocker.
2. **No Docker daemon available in this development environment** — `apps/api/Dockerfile` is written and reviewed but not build-verified. Build and smoke-test it in an environment with Docker before treating it as release-ready (exact commands in `docs/DEPLOYMENT_RUNBOOK.md`).
3. No live BambooHR credentials — the fetch-and-normalize glue gap above can't be closed or reconciled against real data without them.
4. Azure SQL server/database provisioning, ACR access, App Service naming confirmation, Graph server-side credential, and DNS/monitoring setup — none of these have been requested or confirmed yet (FLOW.md §17's list); local development has not been blocked on any of them.
5. Legacy Power Pages tabs with no exported markup (Leave, Calendar, Certifications, ShiftTimes, FAQs, Resources) — only JS/CSS evidence exists in the cloned repo; full pixel-level parity for any eventually approved for rebuild would need either live portal access or the missing `.source.html` exports.

## Next steps toward UAT

1. Obtain a dev-tenant Entra app registration (SPA platform, redirect URI for local dev, API scope exposed on a companion backend app registration) and confirm the frontend's protected pages render/function end-to-end.
2. Build and smoke-test the API Docker image in an environment with Docker.
3. Complete the BambooHR fetch-and-normalize glue so Gate 3's tested sync stages run against real BambooHR data; then run and record a real reconciliation pass (`docs/DATA_MIGRATION_RECONCILIATION.md`).
4. Build the remaining admin frontend surfaces (view-as trigger, manager-employee/BP assignment management UI) — backend is ready for all three.
5. Provision Dev Azure SQL and cut the first non-SQLite migration run against it.
6. Begin FLOW.md §16 cutover steps only after the above are complete and UAT is accepted.
