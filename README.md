# Diji Customer Portal

Clean-room Next.js + FastAPI + Azure SQL replacement for the legacy Power Pages/Dataverse Dijital Team customer portal. See [`FLOW.md`](FLOW.md) for the full build-authoritative spec and `docs/` for discovery/parity/status records.

## Repository layout

```
apps/web/          Next.js (TypeScript, App Router) frontend
apps/api/           FastAPI backend (SQLAlchemy 2.x + Alembic, Azure SQL in uat/prod)
database/migrations/  Alembic migrations (script location for apps/api's alembic.ini)
database/seed/         Synthetic dev/test seed data — never real personal data
docs/                Discovery, parity, authorization, deployment, and delivery-status records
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
cp .env.example .env.local   # real Entra values require an app registration — see docs/DELIVERY_STATUS.md
npm run dev      # local dev server
npm run build    # production build
npm test         # vitest component tests
npm run lint     # eslint
```

Sign-in requires a Microsoft Entra app registration (`NEXT_PUBLIC_ENTRA_*` env vars). Without one, protected pages show an explicit "sign-in is not configured" notice rather than a mock/bypassed signed-in state.

## Database migrations

Alembic is configured from `apps/api/alembic.ini` (`script_location` points at `database/migrations`). Always run Alembic commands from `apps/api`:

```bash
cd apps/api
python -m alembic revision --autogenerate -m "description"
python -m alembic upgrade head
python -m alembic downgrade -1   # verify a migration is reversible
```

## Container image (API)

```bash
cd apps/api
docker build -t diji-customer-portal-api:<git-commit-sha> .
```

Not build-verified in this development environment (no Docker available) — see `docs/DEPLOYMENT_RUNBOOK.md`.

## Handover documentation

- [`docs/REPOSITORY_INVENTORY.md`](docs/REPOSITORY_INVENTORY.md) — legacy and new-project paths, reuse/discard findings.
- [`docs/UI_PARITY.md`](docs/UI_PARITY.md) — legacy-to-new screen evidence and parity status.
- [`docs/API.md`](docs/API.md) — endpoint catalogue against FLOW.md's required list.
- [`docs/AUTHORIZATION_MATRIX.md`](docs/AUTHORIZATION_MATRIX.md) — roles, relationships, endpoint policy, test coverage.
- [`docs/DEPLOYMENT_RUNBOOK.md`](docs/DEPLOYMENT_RUNBOOK.md) — build/promote/migrate/smoke-test/rollback.
- [`docs/DATA_MIGRATION_RECONCILIATION.md`](docs/DATA_MIGRATION_RECONCILIATION.md) — source→target mapping and validation evidence.
- [`docs/DELIVERY_STATUS.md`](docs/DELIVERY_STATUS.md) — what's complete, tested, blocked, or deferred, updated per gate.

## Status

Gates 0–6 (FLOW.md §12) have a real, tested vertical slice in place: foundation, identity/authorization, BambooHR sync (fixture-tested), the portal UI (dashboard/staff/leave), and an admin console. See `docs/DELIVERY_STATUS.md` for exactly what is complete, tested, blocked, or deferred as of the latest commit — most notably, no Microsoft Entra app registration exists yet, so sign-in cannot be exercised end-to-end in a browser.
