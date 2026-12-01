# Instructions for coding agents

This repo is worked on by both people and AI coding agents. Follow these rules.

## Before editing anything

1. **Inventory the repo state.** Run `git status`, `git branch -a`, `git tag`, `git worktree list`, `git log --all --graph --oneline -30`. This repo routinely has several long-lived branches and more than one worktree checked out.
2. **Identify the authoritative commit.** It is the tip of `develop` (latest integrated Dev source) unless told otherwise. `main` is the reviewed release baseline. Experimental branches (e.g. a `deploy/*` spike) are **not** authoritative and must not be merged in "to include everything".
3. **Check for user-owned changes.** If a worktree has modified/untracked files you did not create, leave them alone. Never assume the currently checked-out branch is the one you should build on.

## Never do

- `git reset --hard`, `git clean -fd`, `git checkout -- .`, `git push --force`, or delete/rename a shared branch.
- Overwrite newer work using an older environment's artifact (e.g. redeploying a zip pulled from a running App Service). Diff the commits and port the specific change.
- Print, log, or commit a credential, bearer token, connection string, Key Vault secret value, `.env` file, `*.har`, local `*.db`, or database backup. If you need a DB connection for a migration, use `sqlcmd --authentication-method ActiveDirectoryAzCli` (no secret) rather than resolving the Key Vault reference.
- Run a Help script that imports `app` (seeding, scoring, coverage or screenshots) without `scripts/help_safe.py` or
  its `isolate()`. Importing `app` from `apps/api` reads `.env`, which can contain live credentials. Never run the
  operator scripts in `apps/api/scripts/` for documentation work.
- Deploy to any environment other than the one you were explicitly authorized for. Default authorization is **Dev only**.
- Mark work complete without evidence (test output, build output, live health check, deployment id).

## Always do

- Search with `rg` (ripgrep), not `grep -r`.
- Keep changes targeted. Match the surrounding code's style, comment density, and idioms.
- Migrations: guarded and cross-dialect (SQLite + Azure SQL). One Alembic head. `op.batch_alter_table` for schema changes. A non-reversible `downgrade()` raises `RuntimeError`.
- Run the focused tests for what you touched, then the full suite for that side (`pytest` / `vitest`), plus `tsc`, `eslint`, `ruff`, and `next build` as applicable — see `CONTRIBUTING.md`.
- Keep Help up to date in the same change. For every user-visible change, check: articles, screenshots, annotations,
  keywords and synonyms, whether the Portal Assistant can find it, destinations, permissions, What's New references,
  guided tours, and the documentation and assistant tests. Follow `docs/help/AUTHORING.md`. Never tune against the
  verification questions, and never put guide images or restricted Help text in `apps/web`.
- After a deployment, update `docs/releases/ENVIRONMENT_RELEASES.md` with the commit/tag, migration head, and verification result.
- When something genuinely blocks you (paused/quota-exhausted resource, missing credential, ambiguous authoritative branch, a step that needs paid resources or new authority), **stop and report it** rather than guessing or forcing past it.

## Versioning and environment promotion

- Full mechanics live in `docs/releases/RELEASING.md` — read it before cutting a release. This
  section is the short always-loaded summary.
- PATCH (`x.y.Z`) may be bumped automatically for bug fixes and other small,
  backward-compatible changes. MINOR (`x.Y.z`) may be bumped automatically for new
  backward-compatible functionality. **MAJOR (`X.y.z`) must never be bumped without
  Madushanka's explicit, in-conversation approval** — the `docs/releases/RELEASING.md` guard
  (`RELEASE_APPROVAL` + `APPROVE-MAJOR-<version>`) enforces this technically; treat the
  human approval as the actual gate, the file as the proof of it.
- A release promoted through DEV → UAT → PROD must carry the **same commit** end to end.
  Build the API artifact once, record its SHA-256 checksum, and deploy that exact
  artifact unchanged to all three. `apps/web` is rebuilt once per environment (its
  `NEXT_PUBLIC_*` values are baked in at build time — expected and correct; record each
  build's own checksum too), but every such rebuild must use that same commit's
  `NEXT_PUBLIC_GIT_SHA`/`NEXT_PUBLIC_BUILD_ID`/`NEXT_PUBLIC_BUILD_TIME`. If you patch an
  App Service's `GIT_SHA` setting after the fact (e.g. correcting a label), you must also
  rebuild and redeploy that environment's web app with the same corrected values — the
  API setting and the web bundle are two independent places the commit is recorded, and
  they can silently drift apart if only one is updated.
- Verify API metadata (`/api/v1/version`) and web metadata (the served bundle's baked-in
  SHA) **independently** after every deploy — never assume one implies the other.
- DEV may legitimately show a different (newer) commit than UAT/PROD only when it holds
  genuinely unpromoted work. When that's the case, say so explicitly in
  `docs/releases/ENVIRONMENT_RELEASES.md` — "DEV ahead: commit `<sha>` not yet promoted, ships
  `<summary>`" — never leave a DEV/UAT/PROD commit mismatch unexplained.
- After every deploy, update `docs/releases/ENVIRONMENT_RELEASES.md` (already required above) —
  include the version bump size and which rule (PATCH/MINOR/MAJOR) applied and why.

## Environment shape (for context)

- `apps/web` — Next.js (App Router, TypeScript). `NEXT_PUBLIC_*` vars are inlined at build time, so it is a **separate build per environment**.
- `apps/api` — FastAPI + SQLAlchemy 2.x. Azure SQL (`mssql+pyodbc`) in Dev/UAT/Prod; SQLite locally/CI. Migrations are applied by an operator, never on app startup.
- Azure: Linux App Services (Python 3.13 Oryx build for the API, Next standalone zip for the web), Azure SQL Serverless (auto-pauses; can hit a monthly free-tier cap and stay paused until month rollover), Key Vault for secrets, Blob Storage for uploaded media in UAT/Prod.
- The BambooHR sync scheduler runs inside the API process on a cron interval; a DB lock prevents overlapping runs.
