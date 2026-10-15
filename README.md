# Diji Customer Portal

Clean-room Next.js + FastAPI + Azure SQL replacement for the legacy Power Pages/Dataverse Dijital Team customer portal. See [`FLOW.md`](FLOW.md) for the full build-authoritative spec and `docs/` for discovery/parity/status records.

## Repository layout

```
apps/web/          Next.js (TypeScript, App Router) frontend
apps/api/           FastAPI backend (SQLAlchemy 2.x + Alembic, Azure SQL in uat/prod)
apps/api/scripts/    smoke_test.py — live end-to-end check against a running server
database/migrations/  Alembic migrations (script location for apps/api's alembic.ini)
database/seed/         Synthetic dev/test seed data — never real personal data
docs/                Documentation, organized by topic - see docs/README.md for the index
docker-compose.yml   Local-only orchestration (never pushes/deploys anywhere)
```

## Backend (`apps/api`)

Setup:

```bash
cd apps/api
python -m venv .venv
.venv/Scripts/activate        # Windows; use `source .venv/bin/activate` on macOS/Linux
pip install -e ".[dev]"
cp .env.example .env
```

Run migrations (creates `apps/api/dev.db` locally by default):

```bash
python -m alembic upgrade head
```

Seed synthetic dev data (covers every relationship type used by the authorization tests):

```bash
python ../../database/seed/seed_dev.py
```

Run the API:

```bash
python -m uvicorn app.main:app --reload
```

Run tests:

```bash
python -m pytest
```

Health checks: `GET /health/live`, `GET /health/ready` (fails if the database is unreachable).

## Frontend (`apps/web`)

```bash
cd apps/web
npm install
cp .env.example .env.local   # point NEXT_PUBLIC_API_BASE_URL at your running API
npm run dev        # local dev server
npm run build      # production build
npm run start      # serve the production build
npm test           # vitest component tests
npm run lint       # eslint
npm run typecheck  # tsc --noEmit
```

Sign-in requires a Microsoft Entra app registration (`NEXT_PUBLIC_ENTRA_*` env vars). Without one, protected pages show an explicit "sign-in is not configured" notice rather than a mock/bypassed signed-in state — **unless** the backend is running with `ENVIRONMENT=dev`, in which case a clearly-marked "DEV MODE" identity selector appears instead (see below).

## Local role testing without a real Entra tenant

Start the API with `ENVIRONMENT=dev` (the default in `.env.example`). Every protected page then offers a **dev-only identity selector** — pick any seeded user (Portal Admin, Client User, Client Manager of either scope, Diji CS, Diji BP, or a no-relationship/revoked account) and the frontend authenticates as that user via an `X-Dev-User-Email` header instead of a real Entra token.

This bypass is gated entirely by the backend's own `ENVIRONMENT` setting (`app/core/dev_auth.py`) — it is not a frontend flag, cannot be triggered by any client-supplied value, and structurally cannot activate against a UAT/Prod backend (`GET /api/v1/config` truthfully reports `dev_auth_enabled`, and the frontend only ever trusts that). See `docs/architecture/AUTHORIZATION_MATRIX.md` for the full explanation and test coverage.

For a scripted, non-interactive proof, run the API in `dev` mode, seed it, then:

```bash
apps/api/.venv/Scripts/python.exe apps/api/scripts/smoke_test.py
```

This exercises all 9 seeded identities, the full FLOW.md §13 authorization matrix, cross-employee isolation, dashboard, and leave data against a live (not mocked) server.

## Database migrations

Alembic is configured from `apps/api/alembic.ini` (`script_location` points at `database/migrations`). Always run Alembic commands from `apps/api`:

```bash
cd apps/api
python -m alembic revision --autogenerate -m "description"
python -m alembic upgrade head
python -m alembic downgrade -1   # verify a migration is reversible
```

## Live BambooHR sync (real tenant, read-only)

`apps/api/scripts/live_bamboo_sync.py` fetches from the real BambooHR
tenant (credentials in `apps/api/.env`, gitignored, never committed) and
writes only to a separate gitignored database,
`apps/api/data/dev-live.db` — the synthetic role-testing database
(`apps/api/dev.db`) is never touched by this script.

```bash
cd apps/api
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --migrate-only  # apply migrations to dev-live.db
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --check         # connectivity check only
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --dry-run       # fetch/normalize/validate, no writes
.venv/Scripts/python.exe scripts/live_bamboo_sync.py --live          # writes to dev-live.db
```

See `docs/integrations/bamboohr/BAMBOO_MAPPING.md` for the full sanitized field mapping and
`docs/operations/DATA_MIGRATION_RECONCILIATION.md` for the latest real run's counts.

## Switching between the synthetic and live Dev databases

The API reads `DATABASE_URL` at startup (default: `apps/api/dev.db`, the
synthetic seed database used for role-matrix testing). Point it at
`dev-live.db` instead by setting the environment variable for that one
process — `apps/api/.env` itself is left untouched either way:

```bash
# Synthetic (default) - role-matrix testing:
cd apps/api && .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# Real BambooHR-sourced data:
cd apps/api && DATABASE_URL="sqlite:///./data/dev-live.db" .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

(PowerShell: `$env:DATABASE_URL = "sqlite:///./data/dev-live.db"; .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010`.)

## Local container images (never pushed anywhere)

```bash
docker compose build
docker compose up
```

Builds and runs both apps locally (API on :8000, web on :3000, a one-shot `migrate` service applies Alembic first). No `image:`/registry reference in `docker-compose.yml` by design — nothing here can be pushed to ACR or deployed externally. **Not build-verified** in this development environment (no Docker daemon available) — see `docs/operations/DEPLOYMENT_RUNBOOK.md`.

Individual images can also be built directly:
```bash
docker build -t diji-customer-portal-api:<git-commit-sha> apps/api
docker build -t diji-customer-portal-web:<git-commit-sha> apps/web
```

## Contributing & releases

- [`CONTRIBUTING.md`](CONTRIBUTING.md) — branch model (`main` / `develop` / `feature/*` / `fix/*`), PR expectations, test gates, migration rules, secret handling.
- [`AGENTS.md`](AGENTS.md) — instructions for AI coding agents working in this repo.
- [`docs/operations/DEPLOYMENT_WORKFLOW.md`](docs/operations/DEPLOYMENT_WORKFLOW.md) — PR → Dev → UAT → Production promotion, CI gates, rollback.
- [`docs/releases/ENVIRONMENT_RELEASES.md`](docs/releases/ENVIRONMENT_RELEASES.md) — the authoritative record of which commit is running in each environment.
- CI (`.github/workflows/ci.yml`) runs backend (`pytest` / `ruff` / alembic single-head) and frontend (`vitest` / `tsc` / `eslint` / `next build`) on every PR and on pushes to `main` / `develop`. No Azure credentials or real secrets.

## Handover documentation

- [`docs/architecture/REPOSITORY_INVENTORY.md`](docs/architecture/REPOSITORY_INVENTORY.md) — legacy and new-project paths, reuse/discard findings.
- [`docs/qa/UI_PARITY.md`](docs/qa/UI_PARITY.md) — legacy-to-new screen evidence and parity status.
- [`docs/architecture/API.md`](docs/architecture/API.md) — endpoint catalogue against FLOW.md's required list.
- [`docs/architecture/AUTHORIZATION_MATRIX.md`](docs/architecture/AUTHORIZATION_MATRIX.md) — roles, relationships, endpoint policy, test coverage.
- [`docs/operations/DEPLOYMENT_RUNBOOK.md`](docs/operations/DEPLOYMENT_RUNBOOK.md) — build/promote/migrate/smoke-test/rollback.
- [`docs/operations/DATA_MIGRATION_RECONCILIATION.md`](docs/operations/DATA_MIGRATION_RECONCILIATION.md) — source→target mapping and validation evidence.
- [`docs/releases/DELIVERY_STATUS.md`](docs/releases/DELIVERY_STATUS.md) — what's complete, tested, blocked, or deferred, updated per gate.

## Status

A complete local Dev release candidate: Gates 0–6 (FLOW.md §12) have a real, tested implementation — foundation, identity/authorization (with a dev-only local role selector standing in for real Entra), BambooHR sync (fixture-tested), the full portal UI (dashboard/staff/leave, all states), and a complete admin console. Verified this session with a live integrated run (API + frontend together) and a non-mocked end-to-end smoke test. See `docs/releases/DELIVERY_STATUS.md` for exactly what is complete, tested, blocked, or deferred, and the exact prerequisites for UAT/Azure deployment (not started — no Azure resources, ACR, or App Services have been touched).
