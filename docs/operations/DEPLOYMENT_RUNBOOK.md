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

`apps/web` is a standard Next.js app (`npm run build`, `npm start`, or deploy to a Node/edge hosting target such as Azure Static Web Apps / App Service / Container Apps — final choice depends on confirmed Azure hosting decision, FLOW.md §17). Production build is verified working in this repo (see `docs/releases/DELIVERY_STATUS.md`). `apps/web/Dockerfile` uses Next's `standalone` output for a minimal image; **not build-verified** in this environment for the same reason as the API image.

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

Back up UAT/Production before any migration that isn't purely additive. Current migration history (all additive, all verified upgrade/downgrade/upgrade locally against a fresh disposable SQLite database): `d85362a3e05a` ("initial lean launch schema") → `d6af09e342e6` ("add employee manager_name and manager_email") → `ba3939136e14` ("add clients.is_internal_bench") → `a1f2c3d4e5b6` ("add employee mobile_phone") → `b2c3d4e5f6a7` ("add announcement alt_text and updated_by_user_id") → `c3d4e5f6a7b8` ("add announcement attachment columns") → `e4f5a6b7c8d9` ("add clients.classification" — UAT Round 3 Dijital Team/Internal Bench split) → `f5a6b7c8d9e0` ("add view_as_sessions session binding" — UAT Round 3 real View-As) — see `docs/operations/DATA_MIGRATION_RECONCILIATION.md`.

### Applying the UAT Round 3 migrations to a real local database (PowerShell)

Both `e4f5a6b7c8d9` and `f5a6b7c8d9e0` are additive-only (new nullable-with-default/server-default columns; `e4f5a6b7c8d9` also backfills the single pre-existing ambiguous "Dijital Team" client row to `classification="needs_review"` and retires its `source_key` — see `docs/operations/DATA_MIGRATION_RECONCILIATION.md` for exactly why). Still, always back up first. Exact commands used to apply these to this repo's own `dev.db`/`data/dev-live.db` this round (adapt the `-Path`/`-Destination` for UAT/Prod):

```powershell
cd apps\api

# 1. Backup (never skip, even for an additive migration)
Copy-Item -Path .\data\dev-live.db -Destination .\data\dev-live-before-round3-migration.db

# 2. Confirm current revision before touching anything
.venv\Scripts\python.exe -m alembic current

# 3. Confirm there is exactly one head (a branched history would need manual resolution first)
.venv\Scripts\python.exe -m alembic heads

# 4. Upgrade (DATABASE_URL selects which database file - omit it to use the default from .env / dev.db)
$env:DATABASE_URL = "sqlite:///./data/dev-live.db"
.venv\Scripts\python.exe -m alembic upgrade head
Remove-Item Env:\DATABASE_URL

# 5. Post-upgrade verification - row counts must match the backup, and the
#    backfill must have produced exactly the expected needs_review state
.venv\Scripts\python.exe -c "
import sqlite3
before = sqlite3.connect('data/dev-live-before-round3-migration.db')
after = sqlite3.connect('data/dev-live.db')
print('clients before:', before.execute('SELECT count(*) FROM clients').fetchone())
print('clients after: ', after.execute('SELECT count(*) FROM clients').fetchone())
print(after.execute(\"SELECT classification, count(*) FROM clients GROUP BY classification\").fetchall())
"

# 6. API smoke test - start the server against the migrated database and confirm it serves
$env:DATABASE_URL = "sqlite:///./data/dev-live.db"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
# in a second terminal: curl http://127.0.0.1:8010/api/v1/config

# 7. Restore from backup if anything looks wrong (stop the API process first)
Copy-Item -Path .\data\dev-live-before-round3-migration.db -Destination .\data\dev-live.db -Force
```

For UAT/Production, replace the SQLite `Copy-Item` backup step with the platform's real backup mechanism (Azure SQL: a point-in-time restore point or an explicit `BACKUP DATABASE`) before step 4, and never run step 4 there without separate, explicit authorization — this repo's own `dev.db`/`data/dev-live.db` are local development databases, not production data.

## Local Dev testing (this repo's current actual state — read this before the sections above)

Everything above describes the eventual UAT/Prod deployment path, which has not started (see `docs/releases/DELIVERY_STATUS.md`'s Blockers). What actually runs today is two local processes against one of **two** SQLite databases in `apps/api/`:

- **`dev.db`** (default `DATABASE_URL`) — the synthetic seed database (`database/seed/seed_dev.py`, idempotent), used for role-matrix and Playwright e2e testing. See `docs/releases/DELIVERY_STATUS.md`'s "Test accounts" table for the 9 seeded identities.
- **`data/dev-live.db`** — real BambooHR-sourced data (`scripts/live_bamboo_sync.py`), used to verify against real employee/client data with a real signed-in Portal Admin.

Switch between them by setting `DATABASE_URL` for the one backend process — `apps/api/.env` itself is left untouched either way:

```bash
# Synthetic (role-matrix / Playwright testing):
cd apps/api && .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# Real BambooHR-sourced data:
cd apps/api && DATABASE_URL="sqlite:///./data/dev-live.db" .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

Frontend (either backend target — it just talks to whichever one is running on :8010, per `apps/web/.env.local`'s `NEXT_PUBLIC_API_BASE_URL`):

```bash
cd apps/web && npm run dev
```

### Running the test suites locally

```bash
# Backend
cd apps/api && .venv/Scripts/python.exe -m pytest -q && .venv/Scripts/python.exe -m ruff check app

# Frontend unit tests
cd apps/web && npm run lint && npm run typecheck && npm test -- --run && npm run build

# Frontend end-to-end (real browser, real running servers) - run the
# synthetic-DB backend first (above), then in another terminal:
cd apps/web && npm run test:e2e
```

The Playwright suite (`apps/web/e2e/role_visibility.spec.ts`) assumes both servers are already running (it does not start them) and targets `http://localhost:3000` by default — override with `E2E_BASE_URL` if needed. It uses the dev identity selector, so it only works against the **synthetic** database — running it against `dev-live.db` will fail (no seeded dev users exist there beyond a real signed-in Portal Admin).

### Manually triggering a live BambooHR sync

```bash
cd apps/api
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --check      # connectivity only
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --dry-run    # no writes
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --live       # writes to dev-live.db
```

Or from the admin UI (`/admin` → "BambooHR synchronization" → "Run sync now"), which calls `POST /api/v1/admin/sync-runs` against whichever database the backend is currently pointed at.

## Smoke tests after deploy

1. `GET /health/live` → `{"status": "ok"}`
2. `GET /health/ready` → `{"status": "ready"}` (fails if the database is unreachable)
3. Sign in via the frontend (requires a confirmed Entra app registration for that environment) and confirm `GET /api/v1/me` returns the expected scope for a known test account.
4. Confirm `GET /api/v1/staff` returns only in-scope employees for that same test account.

## Rollback

- Retain the previous immutable image tag; redeploy it if the new release fails smoke tests.
- Because migrations are additive-only so far (one initial revision), there is no destructive schema change to roll back yet. Once schema changes are non-additive, use a staged backward-compatible approach (FLOW.md §14) and document the specific down-migration command here.

## Cutover (FLOW.md §16)

Not started — the legacy Power Pages portal and legacy FastAPI/BambooHR sync remain the system of record. This new stack has not been pointed at real BambooHR/Entra data, reconciled against the legacy system, or accepted through UAT. See `docs/releases/DELIVERY_STATUS.md` for exact next steps.
