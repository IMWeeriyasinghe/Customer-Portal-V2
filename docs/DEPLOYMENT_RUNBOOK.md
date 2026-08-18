# Deployment Runbook

Status: **drafted from FLOW.md's fixed decisions; not yet executed against real Dev/UAT/Prod infrastructure** — no Azure resources, ACR access, or Entra app registrations have been provisioned or confirmed yet (FLOW.md §17). This runbook is accurate for what the immutable-build/promote process *will* look like once those external prerequisites exist; commands are given as written, not as evidence they were run against live infrastructure.

## Build once, promote unchanged (FLOW.md §3, §15)

```
REPO → test/build once → immutable image/version → Dev → UAT → Prod
```

Never rebuild for Production. Never create environment-specific branches of business logic.

### Backend image

```bash
cd apps/api
docker build -t diji-customer-portal-api:<git-commit-sha> .
```

Suggested ACR-qualified tag once a registry is confirmed:
```
<acr-name>.azurecr.io/diji-customer-portal-api:<git-commit-sha>
```

**Status**: `apps/api/Dockerfile` is written (Python 3.12-slim base, installs `msodbcsql18` for Azure SQL connectivity via `pyodbc`, runs `uvicorn app.main:app`) but **has not been build-verified** in this environment — no Docker daemon is available here. Build and verify it in an environment with Docker before treating the image as release-ready:
```bash
cd apps/api
docker build -t diji-customer-portal-api:local .
docker run --rm -p 8000:8000 -e DATABASE_URL=sqlite:////tmp/dev.db -e ENVIRONMENT=dev diji-customer-portal-api:local
curl http://localhost:8000/health/live
```

### Frontend

`apps/web` is a standard Next.js app (`npm run build`, `npm start`, or deploy to a Node/edge hosting target such as Azure Static Web Apps / App Service / Container Apps — final choice depends on confirmed Azure hosting decision, FLOW.md §17). Production build is verified working in this repo (see `docs/DELIVERY_STATUS.md`). `apps/web/Dockerfile` uses Next's `standalone` output for a minimal image; **not build-verified** in this environment for the same reason as the API image.

### Local Docker Compose (local-only — never pushes or deploys anywhere)

```bash
docker compose build
docker compose up
```

Runs a one-shot `migrate` service (`alembic upgrade head` against a named volume), then `api` (port 8000) and `web` (port 3000), wired together with `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`. **Not build-verified** in this development environment — no Docker daemon is available here; `docker-compose.yml` syntax has been validated (`yaml.safe_load`) but the actual builds have not been run. Do not log in to or push to ACR from this compose file — it has no `image:`/registry reference by design.

## Environment configuration

Physically separate Dev/UAT/Prod (FLOW.md §3). Required app settings per environment — see `apps/api/.env.example` and `apps/web/.env.example` for the full names:

| Setting | Backend/Frontend | Notes |
|---|---|---|
| `ENVIRONMENT` | Backend | `dev`/`uat`/`prod` — fails closed (missing Entra/DB config) outside `dev`/`test`. **Only `dev` enables the `X-Dev-User-Email` local identity bypass** (`app/core/dev_auth.py`) — never set this to `dev` in UAT/Prod; doing so would also disable the Entra-required fail-closed validation and permit SQLite, which are much bigger red flags that make such a misconfiguration obvious in review |
| `DATABASE_URL` | Backend | Azure SQL connection string in uat/prod; sqlite permitted only in dev/test |
| `ENTRA_TENANT_ID`, `ENTRA_API_AUDIENCE`, `ENTRA_ALLOWED_ISSUERS` | Backend | Per-environment Entra app registration (external prerequisite, not yet provisioned) |
| `ALLOWED_ORIGINS` | Backend | Comma-separated; must list the exact frontend origin(s) for that environment |
| `BAMBOO_COMPANY_DOMAIN`, `BAMBOO_API_KEY` | Backend | Required once live sync is enabled; not needed for the current fixture-tested sync code |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | Must point at that environment's backend |
| `NEXT_PUBLIC_ENTRA_TENANT_ID`, `NEXT_PUBLIC_ENTRA_CLIENT_ID`, `NEXT_PUBLIC_ENTRA_API_SCOPE` | Frontend | Per-environment Entra SPA app registration (external prerequisite) |

## Database migration

Apply the matching Alembic revision before/with the matching API release, via a controlled job (never auto-applied on container start — see the `Dockerfile`'s comment):

```bash
cd apps/api
python -m alembic upgrade head
```

Back up UAT/Production before any migration that isn't purely additive. Current migration history: single revision `d85362a3e05a` ("initial lean launch schema"), verified upgrade/downgrade round-trip locally against SQLite (see `docs/DATA_MIGRATION_RECONCILIATION.md`).

## Smoke tests after deploy

1. `GET /health/live` → `{"status": "ok"}`
2. `GET /health/ready` → `{"status": "ready"}` (fails if the database is unreachable)
3. Sign in via the frontend (requires a confirmed Entra app registration for that environment) and confirm `GET /api/v1/me` returns the expected scope for a known test account.
4. Confirm `GET /api/v1/staff` returns only in-scope employees for that same test account.

## Rollback

- Retain the previous immutable image tag; redeploy it if the new release fails smoke tests.
- Because migrations are additive-only so far (one initial revision), there is no destructive schema change to roll back yet. Once schema changes are non-additive, use a staged backward-compatible approach (FLOW.md §14) and document the specific down-migration command here.

## Cutover (FLOW.md §16)

Not started — the legacy Power Pages portal and legacy FastAPI/BambooHR sync remain the system of record. This new stack has not been pointed at real BambooHR/Entra data, reconciled against the legacy system, or accepted through UAT. See `docs/DELIVERY_STATUS.md` for exact next steps.
