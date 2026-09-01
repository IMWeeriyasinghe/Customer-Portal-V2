# Customer Portal V2 — Technical Handover

| | |
|---|---|
| Prepared by | Dijital Team — portal engineering |
| Date | 2026-09-02 |
| Audience | Engineering, DevOps, on-call/support |
| Status | **Distribution ready** |
| Companion documents | `docs/RELEASE_NOTES.md` (stakeholder summary), `docs/ENVIRONMENT_RELEASES.md` (living per-environment record — treat as the single source of truth for "what's deployed where"), `docs/CUSTOM_DOMAIN_SETUP.md`, `docs/USER_MANUAL.md`, `docs/DEPLOYMENT_WORKFLOW.md`, `CONTRIBUTING.md`, `AGENTS.md` |

## 1. Repository and branch model

- Private GitHub repo: `https://github.com/IMWeeriyasinghe/Customer-Portal-V2.git`
- Branches: `main` (release-ready, fast-forwarded from `develop` when a
  version is cut), `develop` (integration branch, deployed to Dev),
  `feature/*` / `fix/*` / `docs/*` (work branches, merged via PR).
- CI (`.github/workflows/ci.yml`) runs on every PR and push to
  `main`/`develop`: backend (`pytest`, `ruff`, Alembic single-head check),
  frontend (`vitest`, `tsc`, `eslint`, `next build`). No Azure credentials
  or auto-deploy in CI — deployment is a separate, manual, out-of-band
  step (see §4).
- **Note:** `deploy/dashboard-richtext` is an experimental, un-merged
  branch (an earlier dashboard-layout spike). It is intentionally
  preserved but not part of any released environment — do not assume it
  reflects current behaviour.

## 2. Environments

| | Dev | UAT | Production |
|---|---|---|---|
| Custom domain | customerportal-dev.dijitalteam.com | customerportal-uat.dijitalteam.com | customerportal.dijitalteam.com |
| Resource group | `rg-dt-next-customer-portal-dev` | `rg-dt-next-customer-portal-uat` | `rg-dt-next-customer-portal-prod` |
| Frontend App Service | `app-dt-next-customer-portal-web-dev` | `app-dt-next-customer-portal-web-uat` | `app-dt-next-customer-portal-web-prod` |
| API App Service | `app-dt-next-customer-portal-api-dev` | `app-dt-next-customer-portal-api-uat` | `app-dt-next-customer-portal-api-prod` |
| SQL | Azure SQL Serverless, **free-tier** (`useFreeLimit=true`, `BillOverUsage`) | Azure SQL Serverless, paid | Azure SQL Serverless, paid |
| IaC | Manually provisioned (no Bicep param file) | `infra/main.uat.bicepparam` | `infra/main.prod.bicepparam` |

All three currently run the same application build (see
`docs/ENVIRONMENT_RELEASES.md` for the exact commit/tag per environment —
**always check that file rather than assuming**, it is updated on every
deployment).

Region: `southeastasia` throughout. Dev's App Service hostnames carry a
random Azure-assigned suffix (no custom short name was reserved when Dev
was first provisioned) — this is cosmetic and does not affect routing.

## 3. Architecture (brief)

- **Frontend:** Next.js 16 (App Router, TypeScript, Turbopack), deployed
  as a pre-built Next standalone bundle (`SCM_DO_BUILD_DURING_DEPLOYMENT=false`
  on the web App Services — Oryx must not try to rebuild it).
- **API:** FastAPI + SQLAlchemy 2.x, deployed via Oryx zip build
  (`SCM_DO_BUILD_DURING_DEPLOYMENT=true`), served by gunicorn +
  `uvicorn.workers.UvicornWorker` (2 workers), Python 3.13.
- **Database:** Azure SQL, accessed via `mssql+pyodbc`. Schema managed by
  Alembic (`database/migrations`). **Managed-identity SQL auth is a known,
  unfixed defect** (`app/core/db.py`'s token listener collides with
  pyodbc's `Trusted_Connection` behaviour) — every environment currently
  uses a dedicated least-privilege SQL-auth login stored in Key Vault
  instead. Worth a proper fix, out of scope for this release.
- **Auth:** Microsoft Entra ID, MSAL (SPA/PKCE flow, no client secret).
  One dedicated Entra app registration pair (frontend + API) per
  environment — never shared across environments.
- **Content storage:** Azure Blob Storage (`CONTENT_STORAGE_BACKEND=azure`)
  for announcement media/attachments, one storage account per environment.
- **Secrets:** Azure Key Vault, referenced from App Service settings via
  `@Microsoft.KeyVault(...)` references, resolved using each API app's
  system-assigned managed identity. **No secret value has been printed to
  chat or committed to source control at any point in this project's
  history** — verify anew rather than assuming if that ever needs
  re-checking.
- **BambooHR integration:** one external BambooHR company account shared
  across all three environments (not per-environment). In-process
  APScheduler on a fixed UTC cron (`00:00`/`06:00`/`12:00`/`18:00`);
  overlap protected by a `sync_locks` row so only one worker/run proceeds
  at a time. Manual trigger available in Admin → Data Synchronisation,
  Dry Run by default; LIVE requires `ENABLE_BAMBOO_SYNC_WRITES=true` on
  that environment (true on all three today).

## 4. Deployment process (current — manual, not CI-driven)

There is **no automated CD pipeline**. Every deployment this release used
the same manual recipe:

- **API:** zip `apps/api` (app/, scripts/, requirements.txt, alembic.ini,
  startup.sh — excluding `.venv`, `__pycache__`, `tests/`, any `*.db`),
  forward-slash zip entries (PowerShell's `Compress-Archive` writes
  backslash entries that break on Linux App Service — build zips with
  Python's `zipfile` or equivalent instead), `az webapp deploy --type
  zip`.
- **Web:** `next build` with that environment's four `NEXT_PUBLIC_*`
  values set inline (API base URL, Entra tenant/client ID, Entra API
  scope in full `api://<appId>/access_as_user` form) — **a separate build
  per environment**, never one build reused across environments. Assemble
  the standalone bundle with `cp -a` (not `cp -r *`, which silently skips
  the hidden `.next/` subdirectories), zip, `az webapp deploy --type zip`.
- Full recipe and gotchas: `docs/DEPLOYMENT_WORKFLOW.md`.
- **Migrations are applied out-of-band**, not by the app on startup. See
  §5 — this is the single riskiest step in any promotion and deserves
  the most care.

## 5. Database / migrations — read this before promoting to any environment

- Alembic chain has a **single head**; CI enforces this on every PR.
- **Known failure mode, hit twice this release (UAT and Production
  independently):** an environment's `alembic_version` row can be
  *stamped forward* to a revision without that revision's DDL actually
  having been applied (e.g. from an interrupted or partially-applied
  migration run). The app then 500s on first authenticated request with
  `Invalid column name '...'`, while `/health/ready` still looks fine
  (it doesn't touch the affected columns). **Lesson: never trust a
  stamped `alembic_version` alone when promoting — verify the actual
  schema objects exist** (`sys.columns`/`sys.tables`) before assuming a
  migration is safe to skip.
- Fix pattern used both times: guarded, transactional, existence-checked
  DDL mirroring the missing migration's `upgrade()` body (`IF
  OBJECT_ID(...) IS NULL` / `IF COL_LENGTH(...) IS NULL` guards), applied
  via `sqlcmd --authentication-method ActiveDirectoryAzCli` (no secret
  needed — uses the operator's own Azure AD identity, which is the SQL
  server's AAD admin on every environment). Take a full DB copy before
  any Production schema change.
- Migration access requires a temporary single-IP SQL firewall rule
  (removed again immediately after) — App Services themselves reach SQL
  over VNet integration, not the public firewall path, so this never
  affects the running application.

## 6. Feature flags (current state — verify against `docs/ENVIRONMENT_RELEASES.md` before relying on this table, it can drift)

| Flag | Dev | UAT | Production | Effect |
|---|---|---|---|---|
| `DERIVED_ACCESS_READ_ENABLED` | `true` | `false` | `false` | Whether derived Business Partner/Client Manager grants affect what a user can see |
| `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` | `true` | `false` | `false` | Whether derived access is reconciled on a user's login |
| `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | `true` | `false` | `false` | Whether the BambooHR sync's derived-access stage runs |
| `ENABLE_BAMBOO_SYNC_WRITES` | `true` | `true` | `true` | Whether a LIVE (non-dry-run) sync is permitted at all |
| `BAMBOO_SYNC_SCHEDULER_ENABLED` | `true` | `true` | `true` | Whether the automatic 6-hourly sync runs |

UAT and Production intentionally ship the derived-access feature
**dormant** — this was a deliberate rollout decision, not an oversight.
Enabling it on UAT/Production is a three-setting change + API restart,
no code or schema change required.

## 7. Custom domains, TLS, Entra, CORS

Fully documented in `docs/CUSTOM_DOMAIN_SETUP.md`. Summary: each
environment's frontend has its own `dijitalteam.com` hostname bound, a
free auto-renewing App Service Managed Certificate (no external
certificate purchased), an Entra SPA redirect URI added to that
environment's own app registration (existing URIs preserved), and the
API's `ALLOWED_ORIGINS` setting extended with the new origin. API App
Services are not bound to any custom hostname — only the frontend is
public-facing.

## 8. Known issues and follow-ups

| Item | Priority | Notes |
|---|---|---|
| Managed-identity SQL auth doesn't work as coded | Medium | Workaround (dedicated SQL-auth login) is stable; real fix is a `db.py` change, not attempted this release |
| Role-based browser verification not yet performed on custom domains | Medium | Needs a real signed-in operator per role, per environment |
| User Manual screenshots (12 of 14) pending | Medium | Needs an authenticated capture session — see `docs/USER_MANUAL.md` Appendix, Screenshot index |
| Dev Entra `ENTRA_API_AUDIENCE`/`ENTRA_ACCEPTED_AUDIENCES` prefix convention inverted vs UAT/Prod | Low | Cosmetic, Dev-only (hand-provisioned, no IaC); UAT/Prod match the Bicep template |
| Dev has a vestigial `BAMBOO_SYNC_INTERVAL_HOURS` app setting | Low | Unused by current code (fixed cron); safe to remove |
| No automated CD pipeline | Medium | Every deploy this release was manual; worth scoping a proper pipeline |
| Photo endpoint latency (2–7.5s on first view) | Low | Pre-existing, same on all environments; a server-side cache would help |
| `apps/api/app/core/db.py`'s managed-identity path | Medium | See row 1 |

## 9. Security notes

- Never print or commit a secret value, connection string, bearer token,
  or certificate/private key. This was upheld throughout the release —
  every script and document was pattern-scanned before being shared or
  committed.
- All ad-hoc SQL/administrative access used the operator's own Azure AD
  identity (`--authentication-method ActiveDirectoryAzCli`), never a
  stored credential.
- Temporary SQL firewall rules opened for maintenance were always removed
  in the same operation, verified removed.
- `.gitignore` blocks all local database/backup files and their common
  naming variants from ever being committed (`*.db`, `*.db-*`,
  `*.db.bak*`, `*.sqlite*`, `*.bak*`, `*.backup*`).

## 10. Support / escalation

Contact the designated Dijital Team application support channel. For an
incident, capture the environment, timestamp with timezone, the exact
error message, and any `x-correlation-id` shown in an API response —
this is the fastest way to locate the relevant log entry.
