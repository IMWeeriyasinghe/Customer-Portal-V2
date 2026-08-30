# Environment releases

Source of truth for **what commit is running where**. Update this on every deployment
(commit/tag, migration head, verification date + result). Never invent a mapping — if an
environment cannot be conclusively tied to a commit, write `Unknown — requires verification`.

## Current

| Environment | Frontend App Service | API App Service | Git commit / tag | Alembic head | Verification |
|---|---|---|---|---|---|
| **Dev** | `app-dt-next-customer-portal-web-dev` (`rg-dt-next-customer-portal-dev`, southeastasia) | `app-dt-next-customer-portal-api-dev` (same RG) | `develop` @ `1e3b3c5` (tag `dev-2026-08-30`; `e1f4fe0` is the last app-bearing commit, `1e3b3c5` adds only repo-governance docs). API build = `15f8374` (Task 1/2 are frontend-only, no API delta); web build = `e1f4fe0`. | `e2f3a4b5c6d7` (applied to `sqldb-dt-next-customer-portal-dev` 2026-08-30, verify script passed) | 2026-08-30 — API deployed, `/health/live` ok, `/api/v1/config` + OpenAPI reflect all shipped contract changes; web bundle `e1f4fe0` deployed, serves 200 with correct Dev env (API host + Entra client id, no loopback / wrong-env). **Authenticated live checks (dashboard render, carousel, View-As redirect) pending**: `sqldb-dt-next-customer-portal-dev` (Serverless) hit its monthly free-tier compute cap on 2026-08-30 and is paused until the allowance renews at 2026-09-01 00:00 UTC (or until someone opts into overage charges via the Azure Portal). The BambooHR scheduler on the Dev API is therefore also failing every tick until then. |
| **UAT** | `app-dt-next-customer-portal-web-uat` (`rg-dt-next-customer-portal-uat`) | `app-dt-next-customer-portal-api-uat` (same RG) | **Unknown — requires verification.** The deployed UAT web bundle predates commit `db97724` (older News section, no represented-client dashboard card), so UAT is on something at or before `6b871ca` (`release/derived-access-and-richtext`). Not conclusively tied. | Unknown — requires verification | Unknown |
| **Production** | `app-dt-next-customer-portal-web-prod` (`rg-dt-next-customer-portal-prod`) | `app-dt-next-customer-portal-api-prod` (same RG) | **Not deployed.** The App Services exist and report `Running`, but no application build from this repo has been promoted to Production (infra is Bicep-only per `docs/DEPLOYMENT_RUNBOOK.md`). | Not deployed | Not deployed |

## Branch baselines at repo initialization (2026-08-30)

- `main` and `develop` both start from the same authoritative commit (`1e3b3c5`, branch HEAD).
  Rationale: every other local branch (`master`, `release/derived-access-and-richtext`,
  `feat/derived-access-bp-cm`) is fully contained in it; the experimental `deploy/dashboard-richtext`
  branch (2×2-tile dashboard spike) was never deployed and is deliberately **not** merged;
  and Production has never received an application deployment, so there is no separate
  "released to prod" commit for `main` to sit at. `main` and `develop` will diverge at the
  first formal Production release, when `main` is fast-forwarded to the promoted tag.

## History log

| Date | Env | Commit / tag | Migration | Notes |
|---|---|---|---|---|
| 2026-08-30 | Dev | `e1f4fe0` / `dev-2026-08-30` | `e2f3a4b5c6d7` | Repo connected to GitHub. Contains: derived-access corrections, Task 5 prospective View-As, dashboard UAT-parity + carousel rework, View-As→Dashboard redirect. |
