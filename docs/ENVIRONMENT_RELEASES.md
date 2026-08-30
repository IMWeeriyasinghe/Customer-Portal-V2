# Environment releases

Source of truth for **what commit is running where**. Update this on every deployment
(commit/tag, migration head, verification date + result). Never invent a mapping — if an
environment cannot be conclusively tied to a commit, write `Unknown — requires verification`.

## Current

| Environment | Frontend App Service | API App Service | Git commit / tag | Alembic head | Verification |
|---|---|---|---|---|---|
| **Dev** | `app-dt-next-customer-portal-web-dev` (`rg-dt-next-customer-portal-dev`, southeastasia) | `app-dt-next-customer-portal-api-dev` (same RG) | `develop` @ `8688fe9` (tag `dev-2026-08-30`; `e1f4fe0` is the last app-bearing commit). API build = `15f8374` (frontend-only closure since, no API delta); web build = `e1f4fe0`. | `e2f3a4b5c6d7` (applied 2026-08-30, verify script passed) | 2026-08-30 — API + web deployed and healthy (`/health/ready` db ok). Restored test data intact. **BambooHR sync verified end-to-end**: the 12:00 UTC scheduled tick ran `scheduled/LIVE/SUCCESS` in 86 s (run `5a8c242a`), one row (no worker dup — lock works), lock released; `derived_access` reconcile `status=applied` with 0 created / 0 revoked / 0 ambiguous / 0 malformed / 0 errors (matches the read-only dry-run). `DERIVED_ACCESS_*` + `BAMBOO_SYNC_*` all `true`. Dev SQL was on the Azure SQL free offer and paused at the monthly free-compute cap on 2026-08-30; set `freeLimitExhaustionBehavior=BillOverUsage` (user-authorized) to resume — overage now billed for the rest of the month. Authenticated browser verification of the carousel + View-As redirect still to be done by an operator. |
| **UAT** | `app-dt-next-customer-portal-web-uat` (`rg-dt-next-customer-portal-uat`) | `app-dt-next-customer-portal-api-uat` (same RG) | **`uat-2026-08-30` @ `8688fe9`** (promoted from `main`; == `develop` == `dev-2026-08-30`). Deployed 2026-08-30 — prior UAT SQL was at `d1e2f3a4b5c6`. | `e2f3a4b5c6d7` (1-migration delta applied to `sqldb-dt-next-customer-portal-uat` 2026-08-30 via guarded DDL, precondition `d1e2f3a4b5c6` verified) | 2026-08-30 — API + web deployed (`RuntimeSuccessful`). `/health/ready` db ok; `/api/v1/config` = `environment: uat`, **all `derived_access_*` = false** (new derived-access + prospective View-As code ships **dormant** on UAT — safe default, not enabled). OpenAPI reflects every new contract change (`/admin/view-as/candidates`, `StartViewAsRequest.target_email`, nullable `MeOut.user_id`, `ViewAsSessionOut.target_kind/is_prospective`, `ViewAsCandidateOut`). All endpoints 401 (not 500) unauthenticated. BambooHR scheduler on UAT unchanged (was already enabled). Authenticated browser verification to be done by an operator. |
| **Production** | `app-dt-next-customer-portal-web-prod` (`rg-dt-next-customer-portal-prod`) | `app-dt-next-customer-portal-api-prod` (same RG) | **Not deployed.** The App Services exist and report `Running`, but no application build from this repo has been promoted to Production (infra is Bicep-only per `docs/DEPLOYMENT_RUNBOOK.md`). | Not deployed | Not deployed |

## Branch baselines at repo initialization (2026-08-30)

- `main` and `develop` both start from the same authoritative commit (`8688fe9`, branch HEAD).
  Rationale: every other local branch (`master`, `release/derived-access-and-richtext`,
  `feat/derived-access-bp-cm`) is fully contained in it; the experimental `deploy/dashboard-richtext`
  branch (2×2-tile dashboard spike) was never deployed and is deliberately **not** merged;
  and Production has never received an application deployment, so there is no separate
  "released to prod" commit for `main` to sit at. `main` and `develop` will diverge at the
  first formal Production release, when `main` is fast-forwarded to the promoted tag.

## History log

| Date | Env | Commit / tag | Migration | Notes |
|---|---|---|---|---|
| 2026-08-30 | Dev | `e1f4fe0` / `dev-2026-08-30` (`develop` @ `8688fe9`) | `e2f3a4b5c6d7` | Repo connected to GitHub. Contains: derived-access corrections, Task 5 prospective View-As, dashboard UAT-parity + carousel rework, View-As→Dashboard redirect. BambooHR sync verified end-to-end after resolving the free-tier DB pause (`freeLimitExhaustionBehavior=BillOverUsage`). |
| 2026-08-30 | UAT | `uat-2026-08-30` @ `8688fe9` | `e2f3a4b5c6d7` (from `d1e2f3a4b5c6`) | Promoted from `main`. API + web `RuntimeSuccessful`. Derived-access + prospective View-As deployed **dormant** (`DERIVED_ACCESS_*` unset → false). 1-migration delta applied to UAT SQL via guarded DDL. Operator browser verification pending. |
