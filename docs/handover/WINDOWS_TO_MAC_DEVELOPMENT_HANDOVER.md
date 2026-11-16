# Windows → MacBook development handover

Handover of day-to-day development of Customer Portal V2 from the Windows workstation
(`C:\Projects\Diji Projects\Customer Portal V2`) to a MacBook Air (Apple Silicon, M4).
Prepared 2026-11-16. Everything the Mac needs comes from GitHub, plus the
secrets in §D.5, which you recreate yourself. Nothing has to be copied from the Windows disk.

> **Scope:** repository, local development and handover only. No Azure deployment, no
> DEV/UAT/PROD database change and no new feature was made as part of this handover.

---

## A. Project overview

### Purpose
Customer Portal V2 replaces the legacy Power Pages/Dataverse Dijital Team customer portal.
It is built from scratch. Client users, Client Managers and Dijital Team staff (Diji CS / BP)
use it to see their assigned team, leave, calendar and dashboard content. Portal
Administrators use a Management console for access, relationships, team assignments,
invitations, impersonation (View-As), sync, content, data explorer and audit history.
The build spec is [`FLOW.md`](../../FLOW.md).

### Architecture

```
Browser ──MSAL (Entra ID, auth-code + PKCE)──▶ apps/web  (Next.js, App Router, standalone)
   │                                               │ bearer token (scope access_as_user)
   └──────────────────────────────────────────────▶ apps/api (FastAPI)
                                                     ├─ SQLAlchemy 2.x ─▶ Azure SQL (Dev/UAT/Prod) | SQLite (local/CI)
                                                     ├─ BambooHR API (HR source of truth, scheduled sync)
                                                     ├─ Microsoft Graph (Entra directory match, invitation mail)
                                                     └─ Azure Blob (announcement media, UAT/Prod) | local disk (dev)
```

Azure (southeastasia, one resource group per environment): Linux App Services (API: Python
3.13 Oryx build; web: Next standalone zip), Azure SQL Serverless, Key Vault, Blob Storage,
App Insights. IaC is in [`infra/`](../../infra) (UAT/Prod; Dev was provisioned by hand). The
full service inventory is in [`docs/releases/ENVIRONMENT_RELEASES.md`](../releases/ENVIRONMENT_RELEASES.md).

### Technology stack

| Layer | Stack (as pinned in the repo) |
|---|---|
| Frontend | Next.js 16.4.2, React 19.2.8, TypeScript 5, Tailwind CSS 4, `@azure/msal-browser` 5, `@floating-ui/dom` |
| Frontend tests | Vitest 4 + Testing Library + jsdom; Playwright 1.62 (e2e, local only) |
| Backend | Python ≥ 3.12 (CI and Azure use **3.13**), FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, APScheduler, `python-jose`, `azure-identity`, `azure-storage-blob`, `nh3` |
| Backend tests | pytest (+ pytest-asyncio), ruff, mypy |
| DB | SQLite locally/CI; Azure SQL via `mssql+pyodbc` + managed identity in Azure |
| CI | GitHub Actions [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml): backend (ruff, single Alembic head, pytest) and frontend (vitest, tsc, eslint, next build), Ubuntu, Node 20 / Python 3.13 |

### Code structure

```
apps/api/app/api/v1/     admin, calendar, dashboard, data_explorer, dev, invitations, leave, me, public_config, staff, version
apps/api/app/core/       config (settings + fail-closed env rules), db, auth / dev_auth
apps/api/app/services/   permissions (RBAC resolver), scope, impersonation/view_as_*, invitations + mail/, sync/,
                         derived_access*, audit*, entra_directory, scheduler, content_storage …
apps/api/app/integrations/bamboo/  BambooHR client + normalisation + upsert rules
apps/api/app/integrations/graph/   Microsoft Graph directory client
apps/api/scripts/        smoke_test, live_bamboo_sync, promote_portal_admin, cleanup/reconcile utilities
apps/api/tests/          ~150 files; tests/authorization/ is the authorization-matrix suite
database/migrations/     Alembic (script_location of apps/api/alembic.ini). Head: t6a7b8c9d0e1
database/seed/seed_dev.py  synthetic dev data (no real personal data)
apps/web/app/            routes: / (dashboard), /staff, /leave, /calendar, /admin, /help
apps/web/components/     AppShell, AdminView + components/admin/* (Management tabs), tours/help UI, ui/*
apps/web/lib/            api client, msal, config/build metadata, tours/, docs/ (in-app User Guide)
apps/web/__tests__/      Vitest unit/component tests;  apps/web/e2e/  Playwright specs
docs/                    architecture/, operations/, releases/, integrations/bamboohr/, qa/, handover/
```

Important modules and integrations:
- **RBAC.** `app/services/permissions.py` (`compute_permissions`, the single resolver) and
  `require_permission` / `require_any_permission` dependencies. It has granular keys
  (`access_relationships.*`, `team_assignments.*`, `portal_invitations.manage`, …) plus legacy
  keys (`access.manage`, `team_assignments.manage`) that existing holders keep but that can
  no longer be granted. See [`AUTHORIZATION_MATRIX.md`](../architecture/AUTHORIZATION_MATRIX.md).
- **Scope.** `app/services/scope.py`: which employees and clients a caller can see.
- **BambooHR sync.** It runs inside the API process on a cron interval, with a DB lock against overlapping runs.
- **Graph.** Entra directory match (`ENTRA_DIRECTORY_SYNC_ENABLED`) and invitation mail
  (`MAIL_TRANSPORT=null|graph`, policy-gated by `MAIL_INVITATION_POLICY` and an allowlist).
- **Dev identity selector.** With `ENVIRONMENT=dev`, the backend lets the frontend
  authenticate as any seeded user through `X-Dev-User-Email`. Only the backend can turn this on,
  and it can never be enabled on `azure-dev` / UAT / Prod.

---

## B. Current development status

| Item | Value |
|---|---|
| Released version | **2.14.2** (`VERSION`, `RELEASE_MANIFEST`), PATCH, pre-pentest hardening |
| Deployed | Dev, UAT and Prod all on `develop` @ `6d22a49` (PR #90), migration head `t6a7b8c9d0e1` |
| `develop` tip | `232eff5`, release-record docs for v2.14.2 |
| Recent releases | v2.14.0 product tours / Help / What's New (PR #88) → v2.14.1 Invitations Send/Resend label fix → v2.14.2 security hardening (Next 16.4.2, Swagger gated, security headers, staff-photo SSRF guard) |

### In-flight work (this branch: `fix/uniform-effective-access-catalogue`)
**Uniform Effective Access catalogue.** Not merged and not deployed.
- *Frontend* (`EffectiveAccessPanel.tsx`): the permission cards now always show the
  **complete catalogue**. Before, the card list was built from `directly_grantable OR
  held-by-this-user`, so legacy cards appeared for some users and not for others. Now every user sees
  the same cards and only their *state* differs. A legacy card that cannot be granted is shown as
  disabled, with a "Legacy · not newly grantable" badge, a "Not historically held" badge
  when the user does not hold it, and the permissions that replace it. Holders can still revoke it.
- *Authorization fix* (`admin.py`): `GET /api/v1/admin/clients` used to require legacy
  `access.manage` and nothing else. It now also accepts `access_relationships.view` and
  `access_relationships.manage`, which matches its sibling Relationships endpoints. This
  **widens access**, but only to holders of the granular successor to `access.manage`.
  The PR reviewer should approve this explicitly. `AdminView.tsx` loads `clients` under the same set of permissions.
- *Tests*: 6 new backend tests (catalogue is the same for every user, legacy visibility,
  legacy cannot be granted, legacy can be revoked, granular keys can still be granted, `/admin/clients` reachable with
  `access_relationships.view` but `/admin/users` still 403). One existing assertion was
  updated (403 → 200). 2 new frontend tests.
- Version bump: **not yet applied**. This is a PATCH (bug fix plus an authorization consistency
  fix, backward-compatible). Bump `VERSION`/`RELEASE_MANIFEST` to 2.14.3 when it is cut for release.

### Known issues and outstanding work
1. Merge the PR for this branch into `develop` after review (owner approval needed), then
   Dev → UAT → Prod promotion following `docs/releases/RELEASING.md`.
2. **Authenticated operator QC in a browser** is still owed for several releases (`dev_auth_enabled=false`
   on Azure; automation has no non-interactive Entra token path).
3. Deferred security items from v2.14.2: no app-level rate limiting; no full CSP; backend
   transitive advisories (`python-jose`, pillow, pypdf, pyjwt, urllib3) reviewed but not upgraded.
4. Deferred product-tour items: What's New release-centre IA, a dedicated `?` help launcher,
   a zoom/tablet test matrix.
5. Lint debt that already exists (not caused by this branch): `ruff check .` reports ~60 E501/RUF100
   in tests/scripts, so CI's ruff step fails on the whole tree. ESLint has 1 warning
   (`AdminView.tsx` unused `clients`). Leave these for a separate cleanup PR.
6. Frontend `vitest` worker pool is unstable **on the Windows box only** (worker crashes and timeouts
   under memory pressure). At handover, 39 of 40 test files passed one at a time (**537/537**).
   `AdminView.test.tsx` (113 tests) **could not be verified on Windows**: its worker process
   exited unexpectedly after 2 tests. **First thing on the Mac:**
   `npx vitest run --pool=forks __tests__/AdminView.test.tsx`, then the full suite.
7. GitHub branch protection / rulesets cannot be enforced on this private repo's plan. The
   "PRs only into `main`/`develop`" rule is a convention, so keep to it by hand.
8. Open stale PRs #3, #4 and #20 (docs/derived-access) are still open. Triage them separately.

---

## C. Git handover snapshot

| Item | Value |
|---|---|
| Remote | `origin` → `https://github.com/IMWeeriyasinghe/Customer-Portal-V2.git` (private) |
| Integration branch | `develop` (latest integrated Dev source); `main` = reviewed release baseline |
| Handover branch (the Mac checks this out) | **`fix/uniform-effective-access-catalogue`** |
| Branch base | `develop` @ `232eff5b8e4af79ec692ff46155e09e6163c1eb9` (= `origin/develop`, 0 ahead / 0 behind at fetch time) |
| Branch commits on top of base | 1. Effective Access catalogue fix (code + tests) · 2. this handover document |
| Merge into `develop` | **Not done.** Needs the owner's approval through the PR |
| Windows working tree after push | clean, apart from ignored local files (`.env`, `*.db`, `node_modules`, `.venv`, logs, generated PDFs) |
| Stashes / in-progress merges / rebases | none |
| Worktrees | one (the canonical root) |

The final SHA of the branch tip is whatever `git ls-remote origin fix/uniform-effective-access-catalogue`
reports. A commit cannot contain its own hash, so this document records the
base. The push verification is in the PR description and the handover report.

Other local-only branches exist on Windows but are **not part of the handover**. They are older
superseded spikes or merged work (`deploy/dashboard-richtext`, `feat/rbac-0x-*`,
`feat/product-tours-phase1` docs-only commits, `master`, `worktree-agent-*`). `develop` already
contains everything authoritative. Do not push or merge these "to include everything" (see `AGENTS.md`).

---

## D. MacBook setup

### D.1 Required tools

| Tool | Version | Why |
|---|---|---|
| Xcode Command Line Tools | latest | git, compilers for native wheels |
| Homebrew | latest | package manager |
| Python | **3.13** (matches CI and Azure; ≥ 3.12 required) | API |
| Node.js | **20 LTS** (CI) or 22 (Windows box ran 22.21.1); npm ≥ 10 | web |
| GitHub CLI `gh` | latest | PRs, auth |
| Azure CLI `az` | latest | only for operator tasks (Dev reads, release work) |
| `sqlcmd` (go-sqlcmd) | latest | operator migrations with `--authentication-method ActiveDirectoryAzCli` |
| ripgrep `rg` | latest | repo convention (`AGENTS.md`) |
| VS Code + Claude Code | optional | — |

```bash
xcode-select --install
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install python@3.13 node@20 gh azure-cli sqlcmd ripgrep
echo 'export PATH="/opt/homebrew/opt/node@20/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
python3.13 --version && node --version && npm --version
```

### D.2 Clone and check out the handover branch

```bash
gh auth login                       # GitHub.com → HTTPS → browser login (account with repo access)
mkdir -p "/Volumes/SD_APFS/Diji Projects"
cd "/Volumes/SD_APFS/Diji Projects"
git clone https://github.com/IMWeeriyasinghe/Customer-Portal-V2.git "Customer Portal V2"
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2"
git config core.autocrlf input      # LF in the repo; never commit CRLF from the Mac
git switch fix/uniform-effective-access-catalogue
git log --oneline -3                # tip must equal: git ls-remote origin fix/uniform-effective-access-catalogue
```

(Once the PR has been merged: `git switch develop && git pull --ff-only`.)

**Mac project root: `/Volumes/SD_APFS/Diji Projects/Customer Portal V2`.** Every Mac path in
this document is relative to that root. Notes on the external volume:
- Mount the volume before opening the project. Venvs store absolute paths, so if the volume
  name changes, recreate `apps/api/.venv`.
- The path contains spaces, so always quote it in shell commands.
- Keep the volume **APFS**, not exFAT. exFAT has no symlinks and no Unix permissions, and both
  `node_modules/.bin` and the venv need them. Check with `diskutil info /Volumes/SD_APFS | grep Personality`.
- If the volume is *APFS (Case-sensitive)*, it behaves like CI/Linux. That is fine, and it
  catches import-case mistakes early.
- Exclude the volume's `node_modules`/`.venv` from Spotlight and Time Machine if they slow things down.

### D.3 Backend dependencies

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api"
python3.13 -m venv .venv
source .venv/bin/activate           # Windows used .venv\Scripts\activate
pip install --upgrade pip
pip install -e ".[dev]"
```

`pyodbc` is deliberately **skipped on macOS** (`pyproject.toml`: `sys_platform != 'darwin'`).
So the API on the Mac runs against SQLite only, which is the normal local setup. A local
API process cannot connect to Azure SQL, and it does not need to. For operator SQL work use `sqlcmd` with
`--authentication-method ActiveDirectoryAzCli`. If you ever do need pyodbc on the Mac:
`brew install unixodbc` plus Microsoft's `msodbcsql18` tap, then `pip install pyodbc`.

### D.4 Frontend dependencies

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/web"
npm ci                              # always fresh on the Mac — never copy node_modules from Windows
```

`node_modules` includes platform-native binaries (Tailwind oxide, lightningcss, Next SWC, sharp).
The Windows x64 builds do not run on Apple Silicon, so `npm ci` has to fetch the darwin-arm64 ones.

### D.5 Environment configuration (recreate, never copy over unencrypted)

The Windows `.env` files are git-ignored and contain secrets. Recreate them from the templates:

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2"
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env.local
```

`apps/api/.env`, the variables the Windows box has set (names only):

| Variable | Local value / source |
|---|---|
| `ENVIRONMENT` | `dev` (turns on the dev identity selector) |
| `DATABASE_URL` | `sqlite:///./dev.db` |
| `ALLOWED_ORIGINS` | `http://localhost:3000` (add other ports you use) |
| `ENTRA_TENANT_ID`, `ENTRA_API_AUDIENCE`, `ENTRA_ACCEPTED_AUDIENCES`, `ENTRA_ALLOWED_ISSUERS`, `ENTRA_FRONTEND_CLIENT_ID`, `ENTRA_REQUIRED_SCOPE` | **Optional locally.** Only needed to test real Entra sign-in. Use the **Dev** app-registration values (not secrets; see the Entra section of `ENVIRONMENT_RELEASES.md` or the Azure portal) |
| `BAMBOO_COMPANY_DOMAIN`, `BAMBOO_API_KEY` | **Secret.** Only needed for `scripts/live_bamboo_sync.py`. Get it from the password manager or Key Vault (`kv-dt-next-portal-dev`), **not** by copying the Windows file |
| `ENABLE_BAMBOO_SYNC_WRITES` | `false` unless you deliberately run a live sync into `data/dev-live.db` |

`apps/web/.env.local`:

| Variable | Local value |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8010` (the Windows convention) or `http://localhost:8000` (uvicorn default). It must match the port the API runs on |
| `NEXT_PUBLIC_ENTRA_TENANT_ID` / `_CLIENT_ID` / `_API_SCOPE` | optional locally, Dev registration values (not secrets) |

Keep `.env.local` out of any `next build` aimed at Azure. `next.config.ts` fails a production
build on a loopback API origin unless `ALLOW_LOCAL_API_ORIGIN=true`.

### D.6 Database setup

The local SQLite DB can be recreated in full. **No database transfer is needed** (see §D.10).

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api" && source .venv/bin/activate
python -m alembic upgrade head               # creates apps/api/dev.db at head t6a7b8c9d0e1
python ../../database/seed/seed_dev.py       # synthetic users/clients/employees/announcements
python -m alembic heads                      # must print exactly one head
```

### D.7 Start the app

```bash
# terminal 1 — API
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api" && source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8010
#   check: curl http://127.0.0.1:8010/health/ready  → {"status":"ok",...}

# terminal 2 — web
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/web" && npm run dev                   # http://localhost:3000
```

### D.8 Authentication

- **Local default (no Entra):** with `ENVIRONMENT=dev`, every protected page offers the DEV MODE
  identity selector. Pick a seeded persona (Portal Admin, Client User, Client Manager, Diji CS/BP, …).
- **Real Entra locally (optional):** fill the Entra variables on both sides with the **Dev**
  registration values, and make sure the Dev SPA registration lists `http://localhost:3000` as a
  redirect URI. Changing app registrations is an admin action and is not part of this handover.
- Azure-hosted Dev/UAT/Prod always use real Entra SSO. Sign in through the browser as usual.
  This is unrelated to which machine you develop on.
- Graph (directory match, mail) runs on Azure as the **App Service's managed identity**. It
  does not run locally, and no Graph secret exists to transfer. Locally, `MAIL_TRANSPORT` defaults to `null`
  (writes to a dev outbox and sends nothing).

### D.9 Test commands (same gates as CI)

```bash
# backend
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api" && source .venv/bin/activate
python -m pytest -q
python -m ruff check <files you touched>     # whole-tree ruff has pre-existing debt, see §B
python -m alembic heads

# frontend
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/web"
npx vitest run --pool=forks
npx tsc --noEmit
npx eslint .
NEXT_PUBLIC_API_BASE_URL=https://ci-build-check.example.com \
NEXT_PUBLIC_ENTRA_TENANT_ID=00000000-0000-0000-0000-000000000000 \
NEXT_PUBLIC_ENTRA_CLIENT_ID=00000000-0000-0000-0000-000000000000 \
NEXT_PUBLIC_ENTRA_API_SCOPE=api://00000000-0000-0000-0000-000000000000/access_as_user \
  npx next build
npx playwright install chromium && npx playwright test   # optional; needs both servers running
```

### D.10 What is *not* in Git, and whether to transfer it

| Windows path | What it is | Transfer? |
|---|---|---|
| `apps/api/.env`, `apps/web/.env.local` | config + **BambooHR API key** | **No.** Recreate per §D.5. Get secrets from the password manager or Key Vault |
| `apps/api/dev.db` (+ 5 `dev.db.bak*`) | synthetic seed DB (users/clients from `seed_dev.py`, plus test state such as tour progress) | **No.** Recreate with `alembic upgrade head` + `seed_dev.py` |
| `apps/api/data/dev-live.db` (+ 9 `.bak*`) | local copy of **real BambooHR employee data (PII)** | **No. Do not copy by SSD.** Recreate if needed with `scripts/live_bamboo_sync.py --migrate-only` and then `--live` (needs the Bamboo key and `ENABLE_BAMBOO_SYNC_WRITES=true`) |
| `apps/api/data/media/announcements/*.png` (6 files) | images uploaded by hand to local Dashboard Content during testing | **No.** Throwaway dev test content. Upload new images through Management → Dashboard Content if needed |
| `docs/handover/*.pdf/.html/.docx`, `docs/releases/Customer_Portal_V2_*.pdf` | generated renders (ignored by design) | Optional. They can be regenerated from the tracked Markdown. Copy them only if you want the exact earlier exports |
| `node_modules/`, `.venv/`, `.next/`, caches, `*.log`, `.claude/` | build output / machine-specific | **Never.** |

**Conclusion: no manual SSD transfer is required.** The only manual step is recreating the two
env files, and the Bamboo key only if you need live sync.

---

## E. Development continuation

### Resume the latest work
1. Check out `fix/uniform-effective-access-catalogue` (§D.2), install (§D.3–D.4) and seed (§D.6).
2. Open the PR for this branch on GitHub. Check that CI ran, then review and merge it **into `develop`**
   (owner decision).
3. Run a manual check of the Effective Access panel. Sign in as Portal Admin, go to Management → Access →
   Effective access, and pick two different users. Both must show the same set of cards. Legacy
   `team_assignments.manage` / `access.manage` cards are disabled for a non-holder and show their
   replacement keys.
4. Release: PATCH bump to 2.14.3 (`VERSION`, `RELEASE_MANIFEST`,
   `python scripts/check_version.py --from-manifest --previous 2.14.2`), then Dev → UAT → Prod per
   `docs/releases/RELEASING.md` and `docs/operations/DEPLOYMENT_WORKFLOW.md`. Record each deploy in
   `docs/releases/ENVIRONMENT_RELEASES.md`.

### Recommended next activities
- A separate lint cleanup PR so that CI's whole-tree `ruff check .` is green again.
- Triage the stale open PRs (#3, #4, #20) and the local-only Windows branches.
- The operator browser QC that is still owed (§B.2), and the deferred security items before or after the pentest.

### Key architectural decisions (keep them)
- One RBAC resolver (`compute_permissions`). Routes declare permissions through `require_permission`
  / `require_any_permission`. The backend is authoritative, and the frontend only hides controls.
- Legacy permission keys stay revocable and visible but cannot be granted anew. Granular keys replace them.
- Migrations are applied **by an operator, never on app startup**. Exactly one Alembic head.
  They must work in both SQLite and Azure SQL (`op.batch_alter_table`, no `IS <literal>`). A
  `downgrade()` that cannot be reversed raises `RuntimeError`.
- Build once, promote the same commit: one API artifact (with its SHA-256 recorded) for Dev/UAT/Prod. The web app is
  rebuilt per environment because `NEXT_PUBLIC_*` values are baked in at build time.
- Secrets live in Key Vault. App Services use managed identity for SQL, Blob and Graph.

### Conventions
`AGENTS.md` and `CONTRIBUTING.md` are binding. The essentials:
- branches `feature/*` / `fix/*` off `develop`, PR into `develop`, no direct pushes to `main`/`develop`,
  squash merge, CI green
- PATCH and MINOR bumps can happen automatically. **MAJOR needs Madushanka's explicit approval**
- never `reset --hard`, `clean -fd`, force-push, or commit `.env`, `*.db` or `*.har`
- docs go in topic folders under `docs/` with `SCREAMING_SNAKE_CASE.md` names and repo-relative links

### Git workflow across Windows and Mac
- GitHub is the only sync channel. Before switching machines: commit, `git push`, and check
  `git status -sb` shows no `ahead`. On the other machine: `git fetch && git switch <branch> && git pull --ff-only`.
- Never move work between machines by copying folders, zips or SSD.
- Keep `core.autocrlf` as `true` on Windows and `input` on the Mac. Shell scripts and Dockerfiles are
  already LF in the index.
- macOS's default filesystem is case-insensitive, like Windows, but Azure/Linux and CI are case-sensitive.
  Keep import paths exactly matching file-name case (there are no case collisions in the repo today).
- If Windows is kept as a second machine, treat it as just another clone: fetch before you start work.

---

## F. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `ModuleNotFoundError: app` when running scripts | run from `apps/api` with the venv active. Script docstrings show Windows `.venv/Scripts/python.exe`; on the Mac use `.venv/bin/python` |
| API refuses to start: "sqlite is not permitted…" | `ENVIRONMENT` is not `dev`/`test`. Set `ENVIRONMENT=dev` in `apps/api/.env` |
| `/health/ready` fails | DB missing or behind. Run `python -m alembic upgrade head` |
| `no such table` / missing column | local DB older than the code. Run `alembic upgrade head` (or delete `dev.db` and reseed) |
| Web shows "Sign-in is not configured" | normal without Entra vars, unless the API runs with `ENVIRONMENT=dev`. Then the DEV MODE selector appears. Check `NEXT_PUBLIC_API_BASE_URL` points at the running API |
| Browser CORS errors | add the web origin (e.g. `http://localhost:3000`) to `ALLOWED_ORIGINS` and restart the API |
| `next build` fails on the API origin | loopback URL in `.env.local` during a prod build. Use real values or `ALLOW_LOCAL_API_ORIGIN=true` locally only |
| Entra `AADSTS50011` redirect mismatch | `http://localhost:3000` is not a redirect URI on the Dev SPA registration (admin change) |
| 401 with a real token | audience/issuer mismatch. `ENTRA_ACCEPTED_AUDIENCES` must include the bare API client-id GUID, and `ENTRA_ALLOWED_ISSUERS` both the v1 and v2 issuers of the tenant |
| `pip install` fails on `pyodbc` | should not happen (it is skipped on darwin). If it was forced, `brew install unixodbc` |
| Native module errors (`lightningcss`, `@tailwindcss/oxide`, SWC) | `node_modules` came from another OS or arch. `rm -rf node_modules && npm ci` |
| Rosetta/x86 mix-ups | make sure Homebrew is under `/opt/homebrew` (arm64) and `node -p process.arch` prints `arm64` |
| Port 8010/3000 in use | `lsof -i :8010` then kill the process, or pick another port and update `.env.local` |
| Live Bamboo sync tests / scripts fail | need `BAMBOO_*` in `.env` and `data/dev-live.db` migrated (`--migrate-only`) |
| `vitest` worker crashes | use `--pool=forks` (as CI does), and reduce `--maxWorkers` if memory is tight |

---

## G. Mac migration checklist

- [ ] Tools installed: `python3.13 --version`, `node --version` (20.x/22.x, `arm64`), `gh auth status`, `rg --version`
- [ ] `/Volumes/SD_APFS` mounted, formatted APFS
- [ ] Repo cloned to `/Volumes/SD_APFS/Diji Projects/Customer Portal V2`. `git switch fix/uniform-effective-access-catalogue` done. `git rev-parse HEAD` equals `git ls-remote origin fix/uniform-effective-access-catalogue`
- [ ] `git status` clean. This file exists at `docs/handover/WINDOWS_TO_MAC_DEVELOPMENT_HANDOVER.md`
- [ ] `apps/api/.venv` created, `pip install -e ".[dev]"` succeeded
- [ ] `apps/api/.env` and `apps/web/.env.local` recreated from the templates (no Windows copy)
- [ ] `alembic upgrade head` → `alembic heads` shows one head `t6a7b8c9d0e1`. `seed_dev.py` ran
- [ ] `python -m pytest -q` all passing (Windows reference: **1425 passed**)
- [ ] `npm ci` succeeded. `npx tsc --noEmit` clean. `npx eslint .` 0 errors. `npx vitest run --pool=forks` all passing
- [ ] API up: `curl http://127.0.0.1:8010/health/ready` → ok
- [ ] Web up at `http://localhost:3000`. The DEV MODE selector appears, and signing in as Portal Admin opens `/admin`
- [ ] Effective Access panel shows identical card sets for two different users
- [ ] (optional) `npx next build` with the CI placeholder env succeeds
- [ ] (optional, operator) `az login` works. `sqlcmd --authentication-method ActiveDirectoryAzCli` reaches Dev read-only
- [ ] Test round trip: make a trivial commit on a scratch branch, push it, and confirm it on GitHub. Delete the scratch branch
