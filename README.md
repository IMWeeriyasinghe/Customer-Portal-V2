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

## Status

This project is under active build-out following FLOW.md's gated sequence. See `docs/DELIVERY_STATUS.md` for exactly what is complete, tested, blocked, or deferred as of the latest commit.
