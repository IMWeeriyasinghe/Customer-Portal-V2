# UAT → Production Deployment Plan

Self-contained handover doc. Written at the end of the UAT deployment session so a
**new chat with zero prior context** can execute this end to end. Read this whole
file before doing anything — it captures facts, decisions, and gotchas discovered
live during UAT that must not be rediscovered the hard way in prod.

> **STATUS UPDATE (2026-08-30) — this plan has been executed; §1 "ground truth" is now historical.**
> - The plan was carried out on **2026-08-26** (see `docs/operations/PROD_DEPLOYMENT_HANDOVER.md`): Prod
>   infrastructure, Entra apps, Key Vault secrets, schema bootstrap, backend + frontend deploy, and
>   one controlled live BambooHR sync all completed for commit `56dfb30`.
> - Prod was then **promoted to `8688fe9`** (tag `prod-2026-08-30`) on **2026-08-30**, with a
>   guarded Alembic catch-up (`d1e2f3a4b5c6` → `e2f3a4b5c6d7`).
> - **§1 is stale:** the repo is no longer local-only — it has a private GitHub remote (`origin`) and a
>   `main` / `develop` / `feature/*` / `fix/*` branch model; Dev/UAT/Prod all run `8688fe9`, not
>   `56dfb30`. Treat §1's "code baseline" and "both Dev and UAT are running this exact commit" lines
>   as a 2026-08-26 snapshot only.
> - The current source of truth for what is deployed where is **`docs/releases/ENVIRONMENT_RELEASES.md`**.
> - The phase structure in §5 remains a valid template for any **future** Prod cutover; re-verify §1
>   against live state before reusing it.

## 0. How to use this document

Paste this file's path to the new session and say "execute the prod deployment
plan in docs/operations/PROD_DEPLOYMENT_PLAN.md." The new session should:
1. Re-verify every fact in §1 (state may have changed since this was written).
2. Follow the same phased, approval-gated structure as the original UAT task
   (discovery → cost approval → IaC → provisioning → app config → schema →
   backend/frontend deploy → domain → BambooHR → monitoring → verification →
   performance → handover). Do not skip phases or batch approvals.
3. Never create/change a cost-bearing Azure resource, touch Dev or UAT, or run a
   live BambooHR sync against prod without the owner's explicit approval in the
   same format used for UAT (see the original task prompt's approval-gate
   templates if available, otherwise: state the exact action, cost, and
   alternatives, and wait for an explicit APPROVE).

## 1. Ground truth as of this writing

- **Subscription:** `Dijital Team IT Production`, id `7d97cf51-ba0a-4dca-ace4-9d0be5792ace`
- **Tenant:** `2abce006-6ea2-4675-b39d-33e0a54c46c7`
- **Deploying identity used throughout Dev/UAT work:** `sa-paymentslip@dijitalteam.com`
  (object id `c2d2155f-5573-4b50-ba98-0da8e2032dca`) — holds **Contributor only**
  at subscription scope, **not** `Microsoft.Authorization/roleAssignments/write`.
  Any RBAC grants (Owner for a human, Key Vault Secrets User for a managed
  identity) must be done by someone else with sufficient rights — see
  `infra/POST_DEPLOY_RBAC.md` for the exact commands used for UAT; the same
  pattern applies to prod with prod's own resource names.
- **Project owner / admin:** `Madushanka.Weeriyasinghe@dijitalteam.com`
  (object id `c917def8-ce81-4a38-a541-6f3fd1f21347`) — is Portal Admin inside
  the UAT application (a data-level role, granted via
  `apps/api/scripts/promote_portal_admin.py`, not Azure RBAC). Owner grant on
  the UAT resource group was deferred at the owner's request ("not needed for
  the moment") — revisit for prod if broader portal access is wanted.
- **Code baseline:** git commit `56dfb30` on branch `master` (no remote
  configured — this is local-only). Both Dev and UAT are running this exact
  commit as of this writing. **Re-check `git log -1` and re-diff Dev/UAT
  before starting prod** — more commits may have landed since.
- **Dev resource group:** `rg-dt-next-customer-portal-dev` (southeastasia) —
  manually provisioned, no IaC. Frontend hostname has a random suffix:
  `app-dt-next-customer-portal-web-dev-cua8bpdjacddhjck.southeastasia-01.azurewebsites.net`;
  API likewise: `app-dt-next-customer-portal-api-dev-d5byeuezdag3hfc5.southeastasia-01.azurewebsites.net`.
  Do not assume the clean `<name>.azurewebsites.net` form for Dev.
- **UAT resource group:** `rg-dt-next-customer-portal-uat` (southeastasia) —
  fully IaC-provisioned via `infra/main.bicep` + `infra/main.uat.bicepparam`.
  Clean hostnames (no random suffix):
  `app-dt-next-customer-portal-web-uat.azurewebsites.net`,
  `app-dt-next-customer-portal-api-uat.azurewebsites.net`.
- **UAT SQL AAD admin:** `sa-paymentslip` (matches Dev's pattern — the
  deploying identity is its own SQL AAD admin, so schema/bootstrap work never
  needs a second human's involvement). Apply the same pattern to prod.
- **UAT app database credential:** a dedicated least-privilege SQL-auth login
  (`db_datareader`+`db_datawriter` only, no DDL) stored as the `database-url`
  Key Vault secret — managed-identity auth is **not used** despite the
  `.env.example` comment suggesting it (see §2 defect list). Prod needs its
  own distinct SQL-auth login, never reused from UAT/Dev.
- **UAT BambooHR:** dry-run and one controlled live sync already completed
  and verified in UAT (129 clients, 333 employees, 9 leave types). Writes are
  currently **enabled** (`ENABLE_BAMBOO_SYNC_WRITES=true`) so the 6-hourly
  scheduler runs live in UAT going forward, per explicit owner approval.
  **This is UAT policy, not a template for prod** — prod's BambooHR gate must
  be re-run from scratch (§5).
- **UAT Entra app registrations** (do not reuse for prod):
  - `Diji Customer Portal API - UAT`, appId `211c01af-96d3-4e1a-ba34-b4818d1b03af`
  - `Diji Customer Portal Web - UAT`, appId `94eb0896-8e1c-4ff3-b380-e407e58dfcc5`
  - Dev's equivalents: API `49f510b9-87b1-4af6-bacf-2fef776affb6`, Web
    `b199ccac-97e3-4d49-99fa-412e9d4e440a`.
- **Owner's decisions for prod (already made, don't re-ask):**
  - Domain: **either** `customerportal.dijitalteam.com` **or**
    `dijicustomerportal.dijitalteam.com` — owner gave both as candidates,
    final pick still needed before Phase 10 (domain binding). Not a blocker
    for earlier phases.
  - Sizing: start on the **same SKUs as UAT** (App Service B1, SQL
    GP_S_Gen5 1 vCore serverless) and scale later via the same Bicep
    template's parameters — do not over-provision prod "just in case."
  - BambooHR: prod gets the **same explicit approval gate** as UAT — dry-run
    first, then a separate `APPROVE SYNC`-style confirmation before any live
    write, then a separate decision on the recurring scheduler. Do not
    pre-approve live writes as part of general deployment approval.

## 2. Defects and gotchas already found and fixed — do not rediscover these

All of the following are already fixed in the current codebase (commit
`56dfb30`) and/or in `infra/resources.bicep`. A prod deployment from that
commit/template should not hit them, but if anything is rebuilt from an older
state, watch for:

1. **Startup command needs `antenv/bin/` prefix.** Oryx's compressed-artifact
   build path doesn't auto-activate the venv for a custom startup command —
   `gunicorn ...` alone fails with `ModuleNotFoundError: No module named
   'uvicorn'`. Fixed command (already in `infra/resources.bicep`):
   `antenv/bin/gunicorn --chdir /home/site/wwwroot app.main:app --worker-class uvicorn.workers.UvicornWorker --workers 2 --bind 0.0.0.0:8000 --timeout 120`.
2. **`ENVIRONMENT` app setting must be the bare env name** (`uat`, `prod`),
   never `azure-${env}` — only `azure-dev` is an accepted literal in
   `app/core/config.py`. Already correct in the Bicep template
   (`value: environmentName`).
3. **`CONTENT_STORAGE_BACKEND` must be `azure`**, not `azure-blob`. Already
   correct in the Bicep template.
4. **`NEXT_PUBLIC_ENTRA_API_SCOPE` must be the full `api://<appId>/access_as_user`
   URI**, not the bare scope name — MSAL silently fails token acquisition
   otherwise (infinite "Sign in required" loop with no visible error).
   Already computed correctly in the Bicep template
   (`'${entraAcceptedAudiences}/${entraRequiredScope}'`).
5. **Zip-packaging gotchas when deploying from Windows:**
   - PowerShell's `Compress-Archive` writes **backslash** path separators
     into zip entries, which breaks on the Linux App Service (files land
     with literal backslashes in their names instead of real subdirectories,
     e.g. `app\main.py` instead of `app/main.py`, causing
     `ModuleNotFoundError`). Always build zips with .NET's
     `System.IO.Compression.ZipFile` directly, writing forward-slash entry
     names explicitly (see the working pattern used throughout this
     session — search this repo's session history / ask for the exact
     PowerShell snippet if not preserved elsewhere).
   - Bash's `cp -r dir/*` **silently skips dotfiles** (e.g.
     `.next/standalone/.next/` — a hidden directory containing `BUILD_ID`
     and all server manifests). Use `cp -a dir/. dest/` instead, which
     copies hidden files too. Forgetting this produces a frontend that
     builds fine locally but fails at runtime with "Could not find a
     production build in the './.next' directory."
6. **Managed-identity Azure SQL auth is broken as currently coded.**
   `app/core/db.py`'s token-listener path collides with SQLAlchemy's
   `mssql+pyodbc` dialect, which auto-injects `Trusted_Connection=Yes`
   whenever the URL has no username — the ODBC driver then rejects the
   combination of an access token with `Integrated Security` (`FA005`).
   **Workaround in use for both Dev and UAT: SQL-auth with a dedicated
   least-privilege login**, not managed identity. This is a real, unfixed
   backend defect — worth a proper code fix at some point, but out of scope
   for infra work. Use the same SQL-auth workaround for prod's `database-url`
   secret.
7. **Azure SQL serverless auto-pause/resume transient errors** (`40613`,
   `HYT00` login timeout, `08001` TCP resets under concurrent load) are now
   retried transparently at the connection level
   (`app/core/db.py`'s `_attach_connect_resume_retry`, commit `0b1739a`) —
   this is already in the codebase, no action needed, just don't remove it.
8. **RBAC:** the deploying identity cannot grant roles (see §1). Budget for a
   manual RBAC step after `az deployment sub create` — see
   `infra/POST_DEPLOY_RBAC.md` for the exact 3 commands used for UAT
   (Owner grant, Key Vault Secrets User for the API app's managed identity,
   Key Vault Secrets Officer for the deploying service account itself so it
   can write secrets). Update resource names for prod.
9. **Firewall rules for ad-hoc SQL admin work:** removing temporary
   client-IP firewall rules after each admin task (per the "no redundant
   access" instruction followed throughout UAT) does **not** affect the
   deployed app's own connectivity — App Service reaches SQL via VNet
   integration + service endpoint, not the public firewall path. Safe to be
   strict about this for prod too.
10. **`BAMBOO_COMPANY_DOMAIN`** is `dijitalteam` (same BambooHR company/tenant
    for Dev, UAT, and presumably prod — it's one external BambooHR account,
    not one per environment). Confirm with the owner whether prod should
    point at the same BambooHR company domain or a different one before
    configuring this app setting.

## 3. Isolation requirements for prod (same spirit as the original UAT task)

Prod must not reuse, and must never point to:
- Dev's or UAT's SQL database, storage account, Key Vault, or their secrets
- Dev's or UAT's Entra app registrations / client IDs
- Dev's or UAT's frontend/backend URLs
- Dev's or UAT's VNet address range — Dev uses `10.30.0.0/16`, UAT uses
  `10.31.0.0/16`; use `10.32.0.0/16` for prod to keep all three
  non-overlapping in case they're ever peered
- `localhost` / `127.0.0.1` anywhere in prod config

Prod must not modify, restart, scale, redeploy, or otherwise interrupt Dev or
UAT.

## 4. Proposed prod naming (mirrors the Dev/UAT convention)

```
Resource group:            rg-dt-next-customer-portal-prod
App Service Plan:          asp-dt-next-customer-portal-prod
Frontend:                  app-dt-next-customer-portal-web-prod
Backend:                   app-dt-next-customer-portal-api-prod
SQL server:                sql-dt-next-customer-portal-prod
SQL database:               sqldb-dt-next-customer-portal-prod
Key Vault:                 kv-dt-next-portal-prod
Storage account:           stdtnextportalprod
Blob container:            portal-announcements
Virtual network:           vnet-dt-next-customer-portal-prod
App Service subnet:        snet-appsvc-integration-prod
Private-endpoint subnet:   snet-private-endpoints-prod
Domain (owner to confirm):  customerportal.dijitalteam.com OR dijicustomerportal.dijitalteam.com
```

Check name availability before assuming any of these are free (storage
account names are globally unique) — same as was done for UAT.

## 5. Phase-by-phase plan for the new session

Follow the same rigor as the UAT deployment: read-only discovery first,
explicit cost approval before any resource creation, IaC validated with
`what-if` before applying, verify after every phase, never batch multiple
approval gates into one.

1. **Discovery** — re-confirm §1's facts are still current (git log, Dev/UAT
   health, whether anything changed since this doc was written). Confirm
   `rg-dt-next-customer-portal-prod` doesn't already exist. Check the two
   candidate domain names' current DNS/Cloudflare state.
2. **Cost approval** — present the same style of table as UAT's Phase 2,
   using the SKUs from §1 (B1 App Service, GP_S_Gen5 1 vCore SQL,
   Standard_LRS storage, minimal App Insights). Get explicit `APPROVE`
   before creating anything. Remember: prod is still subject to the same
   strict "no cost-bearing action without approval" rule as UAT was —
   nothing about "it's prod now" changes that.
3. **IaC** — reuse `infra/main.bicep` + `infra/resources.bicep` as-is (already
   environment-parameterized); write a new `infra/main.prod.bicepparam`
   modeled on `infra/main.uat.bicepparam` but with prod's own names, a fresh
   `vnetAddressPrefix` (`10.32.0.0/16`), and Entra values left as
   `PENDING-ENTRA-REGISTRATION` placeholders until Phase 5. Run
   `az bicep build`, `az deployment sub validate`, and `az deployment sub
   what-if` before applying — confirm the resource list matches exactly what
   was approved in step 2, with zero changes to Dev or UAT.
4. **Provision** — `az deployment sub create`. Verify names/regions/SKUs/tags
   match. Record the deployment ID.
5. **RBAC** — write and follow a `POST_DEPLOY_RBAC.md`-equivalent for prod
   (Owner grant for the human admin if wanted, Key Vault Secrets User for the
   API app's managed identity, Key Vault Secrets Officer for the deploying
   service account). Confirm with `az keyvault secret list` (should succeed,
   not `ForbiddenByRbac`) before moving on.
6. **Entra app registrations** — create fresh ones:
   `Diji Customer Portal API - Prod`, `Diji Customer Portal Web - Prod`. No
   client secrets (SPA + delegated API, same pattern as Dev/UAT). Grant admin
   consent for the API's own scope + Graph `User.Read`. Push the real appIds
   into app settings (`ENTRA_API_AUDIENCE`, `ENTRA_ACCEPTED_AUDIENCES`,
   `ENTRA_ALLOWED_ISSUERS`, `ENTRA_FRONTEND_CLIENT_ID`,
   `NEXT_PUBLIC_ENTRA_CLIENT_ID`, `NEXT_PUBLIC_ENTRA_API_SCOPE` — note the
   full-URI-format gotcha in §2 item 4).
7. **Key Vault secrets** — create a dedicated least-privilege SQL-auth login
   for prod (never reuse UAT's), store its connection string as
   `database-url`; store a prod BambooHR API key as `bamboo-api-key` (ask the
   owner whether prod uses the same BambooHR company/API key as Dev/UAT or a
   dedicated one — see §2 item 10). Verify both Key Vault references show
   `status: Resolved` via
   `GET .../config/configreferences/appsettings` before moving on.
8. **SQL schema** — bootstrap the API app's managed identity/SQL-auth login
   as a contained DB user with `db_datareader`+`db_datawriter` (same T-SQL
   pattern used for UAT, run via the AAD-admin session). Run
   `alembic upgrade head` using the break-glass admin credential (not the
   least-privilege runtime credential, which correctly has no DDL rights).
   Confirm single head, matches the commit's expected revision.
9. **Backend deploy** — package `apps/api` (app/, scripts/, requirements.txt;
   exclude `.venv`, `__pycache__`, tests) using the correct
   forward-slash-zip method (§2 item 5). Deploy via `az webapp deploy --type
   zip`. Verify `/health/live`, `/health/ready`, `/openapi.json`,
   `/api/v1/config`, and that protected endpoints reject missing auth.
10. **Frontend deploy** — build with prod's `NEXT_PUBLIC_*` env vars set
    (API URL, tenant, client ID, scope — full URI form). Package the
    standalone output correctly (§2 item 5 — `cp -a dir/.`, not `cp -r
    dir/*`). Verify the live JS bundle contains only prod's API URL and
    client ID, no Dev/UAT/localhost leakage.
11. **Domain** — confirm the owner's final pick between the two candidate
    domains, get the exact CNAME/TXT records from the App Service's custom
    domain blade, get them added to Cloudflare (same access blocker as UAT —
    confirm who has Cloudflare access before this phase), then bind + enable
    the free App Service Managed Certificate. This is not required to call
    prod "deployed" — the `.azurewebsites.net` URL works standalone.
12. **BambooHR** — dry-run only first. Present the dry-run numbers to the
    owner. Get an explicit `APPROVE SYNC`-equivalent before enabling
    `ENABLE_BAMBOO_SYNC_WRITES=true` and running one controlled live sync.
    Get a **separate** explicit decision before leaving the recurring
    6-hourly scheduler enabled in live mode — do not assume "the manual sync
    worked" implies approval for the recurring job, same rule as UAT.
13. **Monitoring** — verify App Insights is actually receiving telemetry
    (not just provisioned) via `az monitor app-insights query`, same
    approach as UAT.
14. **Verification** — role-based testing needs real prod users signing in
    at least once (Portal Admin bootstrap via `promote_portal_admin.py`,
    then the built-in View-As feature for other roles — see §6). Test
    cross-client isolation. This cannot be done by an agent alone; needs the
    owner or real users.
15. **Performance** — pull real authenticated timing data the same way as
    UAT (either from a HAR export or direct authenticated API calls), verify
    the fixes from commit `0b1739a` (bounded leave window, lazy photo
    loading, connection retry/pool sizing) are behaving as expected under
    real usage.
16. **Handover report** — same Completed/Blocked/Not-approved/Not-applicable
    status table format as the UAT final report. Do not mark prod
    "Complete" until BambooHR live-sync approval, role testing, and
    performance evidence are all genuinely done or explicitly accepted as
    open by the owner.

## 6. Notes on things that turned out to be non-obvious during UAT

- The **View-As / impersonation feature**
  (`POST /api/v1/admin/view-as`, a real server-enforced session, not a UI
  toggle) is the practical way to do role-based testing without provisioning
  separate real accounts per role — but it can only target an existing
  `User` row, which only exists once someone has signed in at least once.
  There are only three portal assignment types:
  `CLIENT_USER`, `CLIENT_MANAGER`, `DIJI_CS` (plus the separate global
  `is_portal_admin` flag). "Business Partner" is not a distinct sign-in
  role — it's data on the employee record (`manager_name`/`manager_email`).
- **Dry-run BambooHR syncs never persist a `SyncRun` row** — this is
  intentional (the whole transaction rolls back, including the row itself),
  not a bug. Don't waste time debugging why the sync-runs table stays empty
  after a "successful" dry run; the on-screen JSON result at the time is the
  only record.
- The local `scripts/live_bamboo_sync.py` script **cannot** target Azure SQL
  at all — it's hardcoded to a local SQLite dev file. The actual live/dry-run
  mechanism against a real Azure environment is the admin API endpoint
  (`POST /api/v1/admin/sync-runs`), which needs a real Portal Admin bearer
  token (obtainable from a signed-in browser session's DevTools Network tab
  if an agent needs to call it directly — treat any such token as sensitive
  and short-lived, never log or persist it).
- `docs/operations/DEPLOYMENT_RUNBOOK.md`'s migration chain narrative is **stale** — it
  stops several migrations short of the real current head. Trust
  `alembic heads` / `alembic current`, not that doc, for the true migration
  state.

## 7. Approval-gate reminders (do not relax these for "just prod")

- No cost-bearing Azure resource, SKU change, or capacity change without an
  explicit `APPROVE` from the owner, presented with the same cost/alternative
  breakdown format as UAT.
- No live BambooHR write against prod without a separate explicit approval
  after the dry-run numbers are reviewed.
- No DNS/domain change without operational approval, in addition to any cost
  approval if applicable (a DNS zone would be cost-bearing; a Cloudflare
  record on an existing zone is not, but still needs the domain-name
  decision finalized first).
- No destructive/irreversible action (deleting a resource, force-pushing,
  discarding data) without explicit approval, regardless of environment.
