# Production Deployment — Handover Report

Executed against `docs/operations/PROD_DEPLOYMENT_PLAN.md`, commit `56dfb30` on `master`.
Session date: 2026-08-26.

> **STATUS UPDATE (2026-08-30) — this report is a point-in-time record; parts are now superseded.**
> The current source of truth for what is deployed where is **`docs/releases/ENVIRONMENT_RELEASES.md`**.
> Since this report was written:
> - The repo gained a private GitHub remote (`origin`) and a `main` / `develop` / `feature/*` / `fix/*`
>   branch model. `56dfb30` (this report's baseline, then only on local `master`) is a clean ancestor
>   of `8688fe9`.
> - **Phase 8's "single head `2f7a3e8f2f3b`" was later found to be Alembic drift.** Prod's
>   `alembic_version` had been advanced to `d1e2f3a4b5c6` while the DDL of `c1d2e3f4a5b6` +
>   `c2d3e4f5a6b7` never actually ran (only `d1e2f3a4b5c6`'s own announcement-NVARCHAR change was
>   applied) — the identical pattern later seen on UAT. Corrected 2026-08-30 with guarded catch-up
>   DDL (`72_prod_catchup_c1c2_e2.sql`); Prod SQL is now genuinely at `e2f3a4b5c6d7`. A full
>   pre-migration DB copy (`sqldb-dt-next-customer-portal-prod-premigrate-20260830`) was taken first
>   and must not be deleted without sign-off.
> - **Prod was promoted from `56dfb30` to `8688fe9`** (tag `prod-2026-08-30`, == `uat-2026-08-30`)
>   on 2026-08-30 — API + web redeployed, derived-access ships dormant. See `docs/releases/ENVIRONMENT_RELEASES.md`.
> - Outstanding items 1 (Cloudflare DNS for `customerportal.dijitalteam.com`) and 3 (role-based
>   browser verification) below are still open.

## Status by phase

| # | Phase | Status | Notes |
|---|-------|--------|-------|
| 1 | Discovery | ✅ Complete | Git/Azure/UAT state re-verified, matched the plan doc exactly. Unexpected finding: `rg-dt-customer-portal-bamboo-sync-prod` already existed (unrelated resource, not touched). |
| 2 | Cost approval | ✅ Complete | Owner approved B1 App Service / GP_S_Gen5 1 vCore serverless SQL / Standard_LRS / minimal App Insights — same SKUs as UAT. |
| 3 | IaC | ✅ Complete | `infra/main.prod.bicepparam` written, validated, `what-if` confirmed 14 new resources, zero impact to Dev/UAT. |
| 4 | Provision | ✅ Complete | `az deployment sub create` succeeded, all 14 resources created in `rg-dt-next-customer-portal-prod` (southeastasia). |
| 5 | RBAC | ✅ Complete | Owner granted Key Vault Secrets User (API app identity) and Key Vault Secrets Officer (`sa-paymentslip`) — agent verified read-only after the fact. |
| 6 | Entra app registrations | ✅ Complete | `Diji Customer Portal API - Prod` (`80e31324-929e-4ecc-ac14-82d240aaface`) and `Diji Customer Portal Web - Prod` (`5dfca248-16a5-42f8-8d27-1f78b03f30a0`) created, no client secrets, admin consent granted, appIds pushed into app settings. |
| 7 | Key Vault secrets | ✅ Complete | `database-url` (dedicated prod-only SQL-auth login `prodportalruntime`, `db_datareader`+`db_datawriter` only) and `bamboo-api-key` (shared with UAT/Dev per owner's choice) both written and confirmed `Resolved`. |
| 8 | SQL schema | ✅ Complete | `alembic upgrade head` via break-glass admin login; single head `2f7a3e8f2f3b`, 18 tables. |
| 9 | Backend deploy | ✅ Complete | Deployed, verified `/health/live`, `/health/ready`, `/openapi.json`, `/api/v1/config`, auth-rejection on protected routes. |
| 10 | Frontend deploy | ✅ Complete | Deployed, verified live JS bundle contains only prod URLs/IDs, no Dev/UAT/localhost leakage. |
| 11 | Domain | 🟡 Blocked on external action | Owner picked `customerportal.dijitalteam.com`. CNAME + TXT records handed to owner for Cloudflare (agent has no Cloudflare access in this environment). Not yet added as of this report — prod is fully reachable at `https://app-dt-next-customer-portal-web-prod.azurewebsites.net` in the meantime. |
| 12 | BambooHR | ✅ Complete | Dry-run matched UAT baseline exactly (129 clients / 333 employees / 9 leave types). Owner gave explicit `APPROVE SYNC`; live sync ran successfully (129 clients, 333 employees, 338 assignments, 620 leave balances, 1,984 leave requests, zero errors). Owner separately approved leaving the 6-hourly scheduler enabled. |
| 13 | Monitoring | ✅ Complete | App Insights confirmed receiving live telemetry (64 requests/10min during session activity), zero exceptions. |
| 14 | Verification | 🟡 Partial, accepted open by owner | Owner signed in to prod for the first time and was promoted to Portal Admin (`promote_portal_admin.py`), confirmed via DB. Role-based testing (View-As for `CLIENT_USER`/`CLIENT_MANAGER`/`DIJI_CS`) and cross-client isolation checks were **not** performed — owner explicitly accepted this as an open item to test later rather than doing it in this session. |
| 15 | Performance | ✅ Complete | Owner-supplied HAR analyzed. Zero 4xx/5xx across 123 API calls (serverless SQL resume-retry never needed to trigger — no errors either way). N+1 fixes confirmed fast (`/admin/employees` 947ms, `/admin/clients` 700ms, `/staff` 787ms). Lazy photo loading confirmed working (staggered bursts, not all-at-once). **Finding, accepted as a follow-up, not fixed in this session:** individual photo fetches take 2–7.5s on first view — `GET /api/v1/staff/{id}/photo` ([staff.py:237](apps/api/app/api/v1/staff.py#L237)) synchronously proxies to BambooHR's external photo URL on every cache miss, no server-side cache (only a 24h client `Cache-Control` header). Same code path as UAT/Dev, not new to prod. Worth a server-side blob cache as future work. |
| 16 | Handover | ✅ This document | |

## Fixes made to `infra/resources.bicep` during this rollout (template/live drift)

Two real gaps were found between the Bicep template and what was actually needed for a fresh deploy to work — UAT's *live* app settings had been hand-patched at some point after hitting these exact failures, but the template itself was never updated to match. Both are now fixed in the template so a future fresh deploy (prod redeploy, or any new environment) won't repeat them:

1. **API app startup command** was missing `--chdir /home/site/wwwroot` — without it, `antenv/bin/gunicorn` fails to resolve the app module correctly on a fresh Oryx build.
2. **Web app `SCM_DO_BUILD_DURING_DEPLOYMENT`** was `true` in the template but needs to be `false` — the frontend is deployed as a pre-built Next.js standalone bundle with vendored `node_modules`; Oryx re-running `npm install` against that package hangs indefinitely.

Both were caught live during this deployment (via failed/hung `az webapp deploy` attempts), fixed directly on prod, and then synced back into `infra/resources.bicep` + redeployed so template and live state now agree.

## Credentials and secrets

- Prod SQL break-glass admin (`prodportaladmin`) and runtime login (`prodportalruntime`) passwords were generated fresh for prod, never reused from UAT/Dev, and were never printed to chat or committed to git — held only in local temp files deleted immediately after use.
- The BambooHR API key stored in prod's Key Vault is the same key used by UAT/Dev (owner's explicit choice — one BambooHR company account, not per-environment).
- The bearer token used for the Phase 12 sync calls (owner's own session token) was used only for those calls and discarded immediately after.

## Outstanding items for the owner

1. **Add the two DNS records** in Cloudflare for `customerportal.dijitalteam.com` (CNAME to `app-dt-next-customer-portal-web-prod.azurewebsites.net`, TXT `asuid.customerportal` → `0CCED44118D03A5D0C5921CA18561EA62A5B55B0F50156C0A39D8B4A1C5BCBF1`), then ask the agent to bind the domain + enable the managed certificate.
2. **Remove the SQL firewall rule** `ClientIPAddress_2026-8-26_19-55-24` on `sql-dt-next-customer-portal-prod` — still open from Phase 8/12 admin work, no longer needed (App Service reaches SQL via VNet integration, not this path).
3. **Role-based verification** (View-As testing for each portal role, cross-client isolation) — accepted as open, do at your convenience.
4. **Photo endpoint latency** — accepted as a known follow-up, not a blocker; consider a server-side cache if it becomes a real user complaint.

## Production endpoints

- Web: `https://app-dt-next-customer-portal-web-prod.azurewebsites.net` (→ `https://customerportal.dijitalteam.com` once Phase 11 finishes)
- API: `https://app-dt-next-customer-portal-api-prod.azurewebsites.net`
- Resource group: `rg-dt-next-customer-portal-prod` (southeastasia)
