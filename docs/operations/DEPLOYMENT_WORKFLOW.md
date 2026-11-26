# Deployment workflow

How a change gets from a pull request to Production. Companion to `docs/operations/DEPLOYMENT_RUNBOOK.md`
(which has the raw Azure commands) and `docs/releases/ENVIRONMENT_RELEASES.md` (which records what is
actually running where).

## Principle: build/test once, promote unchanged

```
PR → develop → Dev → tag off main → UAT → (manual approval) → Production
```

Never rebuild business logic per environment. Never deploy an artifact pulled back out of a
running environment. The commit that CI validated is the commit that ships forward.

The one unavoidable per-environment rebuild is the **frontend**: `NEXT_PUBLIC_*` values are
inlined at `next build` time, so each environment gets its own build of the *same commit*
with that environment's public config.

## Branch + PR flow

1. Branch `feature/*` or `fix/*` off `develop`.
2. Open a PR into `develop`. CI runs (below). Get a review; resolve all threads.
3. Merge (squash/rebase) once CI is green.
4. `develop` now represents the next Dev deployment.

## CI gates (`.github/workflows/ci.yml`)

Runs on every PR and every push to `main` / `develop`. No Azure credentials, no real secrets,
no BambooHR — unit tests only.

- **Backend:** `pytest`, `ruff check`, Alembic single-head check.
- **Frontend:** `npm ci`, `vitest run`, `tsc --noEmit`, `eslint`, `next build`.

## Dev deployment (from `develop`)

1. **Migrations first, out-of-band.** Never on app startup (instances would race). Rehearse
   the migration on a throwaway copy, then apply to `sqldb-dt-next-customer-portal-dev`.
   Prefer `sqlcmd --authentication-method ActiveDirectoryAzCli` (no secret) or a guarded
   one-off `alembic upgrade head` run by an operator. Guarded SQL wraps in a transaction and
   asserts the expected prior `alembic_version`.
2. **API:** zip the `apps/api` tree (exclude `.venv`, caches, `tests`, local `*.db`), then
   `az webapp deploy --type zip` (Oryx builds it — `SCM_DO_BUILD_DURING_DEPLOYMENT=true`,
   `PYTHON|3.13`, gunicorn + uvicorn workers).
3. **Web:** `next build` with the Dev `NEXT_PUBLIC_*` set, assemble the standalone bundle
   (`cp -a .next/static .next/standalone/.next/static`, `cp -a public .next/standalone/public`),
   zip with forward-slash entries, `az webapp deploy --type zip`.
4. **Post-deploy health:** `GET /health/live`, `GET /health/ready` (checks the DB),
   `GET /api/v1/config`, and confirm the served web bundle carries the right API host / Entra
   client id and no loopback or wrong-environment values.
5. **Browser verification:** sign in and walk the changed surface. For a dashboard change,
   take a screenshot and compare it side-by-side against the equivalent UAT screen at the
   same viewport.
6. **Record it** in `docs/releases/ENVIRONMENT_RELEASES.md`: commit/tag, migration head, date, result.

> Azure SQL note: `sqldb-dt-next-customer-portal-dev` is Serverless and auto-pauses when idle;
> the first request after a pause returns 503 briefly while it resumes (the API retries).
> It can also hit its **monthly free-tier compute cap** and stay paused until the allowance
> renews at 00:00 UTC on the 1st — during that window nothing that needs the DB will work
> unless someone opts into overage charges in the Azure Portal.

## UAT promotion

1. Cut an annotated tag off `main` (e.g. `uat-2026-09-05`). This is the immutable release.
2. Apply migrations to `sqldb-dt-next-customer-portal-uat` (rehearsed first).
3. Deploy the API and Web from **that tag** (same steps as Dev, UAT App Services + UAT
   `NEXT_PUBLIC_*`).
4. Health checks + browser verification + dashboard screenshot comparison.
5. Record it in `docs/releases/ENVIRONMENT_RELEASES.md`.

## Production release

1. Manual approval (GitHub Environment `production` protection rule).
2. Fast-forward `main` to the approved tag if not already there.
3. Apply migrations to `sqldb-dt-next-customer-portal-prod` (rehearsed on a copy/PITR first;
   have a rollback path).
4. Deploy API + Web from the **same tag** promoted through UAT — no rebuild of logic.
5. Health checks + a focused smoke test.
6. Record it in `docs/releases/ENVIRONMENT_RELEASES.md`.

## Rollback

- **App:** redeploy the previous tag's artifact (App Service deployment slots / `az webapp
  deployment source` history make this fast). Never hand-edit `wwwroot`.
- **Schema:** `alembic downgrade <prev head>` only if the migration's `downgrade()` is
  genuinely safe (some deliberately `raise RuntimeError`); otherwise restore from the
  pre-deploy backup / PITR. Always take a backup immediately before a Prod migration.
- Record the rollback in `docs/releases/ENVIRONMENT_RELEASES.md`.
