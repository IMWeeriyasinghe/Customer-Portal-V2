# Contributing

## Branch model

| Branch | Meaning | Protected |
|---|---|---|
| `main` | Reviewed, release-ready history. Only fast-forwarded from `develop` via a reviewed PR when a version is cut. | yes |
| `develop` | Latest integrated source that is deployed (or intended for) **Dev**. All feature work merges here first. | yes |
| `feature/<slug>` | A new capability. Branch from `develop`, merge back via PR. | no |
| `fix/<slug>` | A bug fix. Branch from `develop` (or `main` for a hotfix, then back-merge). | no |

No direct pushes to `main` or `develop` — always via pull request.

## Pull requests

- Target `develop` (or `main` only for a reviewed hotfix).
- CI must be green (see below). Do not merge a red or pending PR.
- Resolve every review conversation before merge.
- Keep the change focused; unrelated cleanups go in their own PR.
- Squash or rebase-merge so `develop` history stays linear and readable.

## Required test gates (run locally before opening a PR; CI re-runs them)

Backend (`apps/api`, only when backend code changed):

```
python -m pytest -q
python -m ruff check .
python -m alembic heads          # must report exactly one head
```

Frontend (`apps/web`, only when frontend code changed):

```
npm ci
npx vitest run
npx tsc --noEmit
npx eslint .
npx next build                   # with the target env's NEXT_PUBLIC_* set
```

## Help and documentation

Any user-visible change must include its Help updates. Answer the 10 questions in the pull request template, and follow
[`docs/help/AUTHORING.md`](docs/help/AUTHORING.md). CI checks that the control list is current, that guides name the
important controls, and that links, images and access rules are valid. It cannot tell whether a description is
**right**, so reviewers must check that.

## Commits

- Imperative subject, ≤ ~72 chars ("Fix N+1 in /admin/employees", not "fixed stuff").
- Body explains *why* when it is not obvious from the diff.
- One logical change per commit where practical.

## Database migrations

- Every schema change is an Alembic migration in `database/migrations/versions/`.
- Exactly **one** Alembic head at all times (`alembic heads` in CI enforces this). Rebase your migration onto the current head rather than creating a branch point.
- Migrations must be cross-dialect safe: they run against **SQLite** locally/CI and **Azure SQL (mssql+pyodbc)** in Dev/UAT/Prod. Use `op.batch_alter_table` for column/constraint changes; never emit `IS <literal>` (invalid T-SQL) — use SQLAlchemy `true()` / `false()`.
- A `downgrade()` that cannot be safely reversed must `raise RuntimeError` with a clear message rather than silently corrupting data.
- Migrations are applied out-of-band by an operator (they are **not** run on app startup — multiple instances would race). See `docs/operations/DEPLOYMENT_WORKFLOW.md`.

## Dev → UAT → Production promotion

- Build/test **once**; promote the *same* reviewed commit forward. Never rebuild business logic per environment.
- `develop` → Dev. A tagged immutable release off `main` → UAT. The same tag, with manual approval → Production.
- Never deploy an artifact pulled *back* from a running environment (e.g. re-zipping a server's `wwwroot`). Always deploy from a reviewed commit.
- Record every environment deployment in `docs/releases/ENVIRONMENT_RELEASES.md` (commit/tag, migration head, verification date/result).

## Secret handling

- Never commit real credentials, connection strings, bearer tokens, `.env` files (only `*.env.example` templates), downloaded App Service settings, `*.har` captures, local databases, or database backups. `.gitignore` blocks the common cases; do not override it.
- Secrets live in Azure Key Vault, referenced from App Service settings (`@Microsoft.KeyVault(...)`). CI runs unit tests only and needs no real secret.
- If a secret is ever committed, treat it as compromised: rotate it immediately, then scrub history — do not rely on the repo being private.

## Preserving other people's work

- This repo has multiple worktrees and long-lived branches. Before editing, inventory them (`git worktree list`, `git branch -a`) and identify the authoritative commit.
- Never run `git reset --hard`, `git clean -fd`, `git checkout -- .`, or `git push --force` against shared branches.
- Never overwrite newer work with an older environment artifact. Compare commits and port targeted changes instead.
- Leave uncommitted changes in a worktree you did not create alone.
