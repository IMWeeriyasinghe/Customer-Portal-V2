# Delivery Status

Honest, current-as-of-last-commit status per FLOW.md §18/§19. This file is updated as gates progress — treat it as authoritative over any summary given elsewhere.

## Completed and tested

**Gate 0 — Discovery**: Legacy Power Pages portal and legacy FastAPI/BambooHR sync service inspected; findings in `docs/REPOSITORY_INVENTORY.md` and `docs/UI_PARITY.md`.

**Gate 1 — Foundation**: FastAPI skeleton, fail-closed typed settings, SQLAlchemy 2.x models implementing the lean launch schema (15 tables, revised down from FLOW.md's original 18 — see FLOW.md §6's revision note), first Alembic migration (upgrade/downgrade verified), synthetic seed data, `/health/live` + `/health/ready`, Next.js app shell with legacy branding tokens ported verbatim.

**Gate 2 — Identity and authorization**: Entra JWT validation (issuer/audience/signature/expiry/oid, fail-closed on any failure), user provisioning/preassignment-activation policy, centralized scope-calculation service, `GET /api/v1/me`, scoped `GET /api/v1/staff` + `/staff/{id}`, admin-only `POST`/`DELETE /api/v1/admin/view-as` with audit logging. Full FLOW.md §13 authorization matrix (all 15 cases) passing.

**Gate 3 — BambooHR sync**: HTTP client (Basic auth, cursor pagination, retry/backoff) unit-tested against `httpx.MockTransport`; alias/label/normalized field matching and the legacy "safe client resolution"/"never overwrite valid value with blank" rules ported as pure, tested functions; idempotent repository upserts for clients/employees/employee-client-assignments (history preserved via status, never hard-deleted)/leave types/balances/requests; sync orchestrator with dry-run (flush-then-rollback) vs. live (commit) modes and structured `SyncRun.step_results`. Fixture-based tests prove repeated-sync idempotency and that a flagged fetch failure never closes a valid existing assignment.

**Gate 4 (backend) — Dashboard and leave endpoints**: `GET /api/v1/dashboard` (portal-wide announcements), `GET /api/v1/staff/{id}/leave-balances`, `GET /api/v1/staff/{id}/leave-requests`, all scope-tested.

**Gate 4 (frontend) — Portal vertical slice**: Next.js pages for Dashboard (hero + news, loading/empty/error states) and Assigned Staff (search/role-filter/client-filter-admin-only/sort/pagination/detail-drawer, with leave balances/requests folded into the drawer). MSAL.js (`@azure/msal-browser`/`@azure/msal-react`) wired for real Entra sign-in — code-complete but **not exercisable end-to-end** (see Blockers). Component tests (Vitest + Testing Library) cover the Assigned Staff table's filter/sort/detail-load behavior and the Dashboard's loaded/empty/error states.

**Test totals as of this commit**: backend 52 passed (`apps/api`, `pytest`); frontend 7 passed (`apps/web`, `vitest`). Backend `ruff check app` clean. Frontend production build (`next build`) succeeds.

## Known gaps / carried forward within Gate 4

- Assigned Staff's extended fields (phone, DOB, hire date, BP name, manager name/email) exist on the `Employee` model but the BambooHR-fetch-to-normalized-row glue that would populate them isn't wired end-to-end yet — only the sync orchestrator/stages/repositories (fixture-row-driven) are complete. See `app/services/sync/stages.py`'s module docstring.
- Dashboard hero renders only the first active Hero row (no carousel rotation) — the legacy multi-slide carousel UI is simplified for this pass; the data model already supports multiple Hero rows.
- Assigned Staff pagination uses prev/next + page count, not the legacy's numbered-button-with-ellipsis widget.
- No dedicated `/access-denied` route; 401/403 responses render as an inline branded error within the calling page instead.
- `Employee.status` filtering (legacy's exact `121910000`=Active option-set match) isn't enforced by the staff list endpoint yet — currently harmless since Gate 3 sync only ever writes `"Active"`, but should be added before non-active employees can appear in the data.

## Deferred with explicit rationale (not silently dropped)

Per the approved plan's page-parity matrix, these legacy tabs are deferred pending business approval — none are confirmed unused:

- **Profile** — no dedicated FLOW.md P0 capability.
- **Search** — convenience feature, not core workflow.
- **Calendar** — depends on an external Power Automate flow with a hardcoded invoke URL in the legacy JS; needs a real re-plumbing decision.
- **Certifications**, **Shift Times** — real functionality, need a business call on whether still required.
- **FAQs**, **Resources** — static/document-library content, low complexity to add later if approved.

Admin relationship management, audited view-as frontend UI, and sync/audit status views are Gate 5 scope, not yet built (backend view-as and audit logging already exist from Gate 2).

## Blockers requiring external/IT input

1. **No Microsoft Entra app registration exists yet** (FLOW.md §17). The frontend's MSAL sign-in wiring is real, production-shaped code, but cannot be exercised in a browser — there is no tenant ID/client ID/API scope to configure. This is the single blocker preventing any full click-through browser test of a protected page. Backend JWT validation is independently unit-tested against a locally generated key pair, so it does not share this blocker.
2. Azure SQL server/database provisioning, ACR access, App Service naming confirmation, BambooHR non-production credentials, Graph server-side credential, and DNS/monitoring setup — none of these have been requested or confirmed yet (FLOW.md §17's list); local development has not been blocked on any of them.
3. Legacy Power Pages tabs with no exported markup (Leave, Calendar, Certifications, ShiftTimes, FAQs, Resources) — only JS/CSS evidence exists in the cloned repo; full pixel-level parity for the ones eventually approved for rebuild would need either live portal access or the missing `.source.html` exports.

## Next steps toward UAT

1. Obtain a dev-tenant Entra app registration (SPA platform, redirect URI for local dev, API scope exposed on a companion backend app registration) and confirm the frontend's protected pages render/function end-to-end.
2. Complete the BambooHR fetch-and-normalize glue (client → normalized rows) so Gate 3's tested sync stages run against real BambooHR data, not just fixtures.
3. Build Gate 5 (admin relationship management, view-as frontend, sync/audit status views).
4. Complete Gate 6 (full test/build/migration verification, container image, remaining handover docs: `docs/API.md`, `docs/AUTHORIZATION_MATRIX.md`, `docs/DEPLOYMENT_RUNBOOK.md`, `docs/DATA_MIGRATION_RECONCILIATION.md`).
