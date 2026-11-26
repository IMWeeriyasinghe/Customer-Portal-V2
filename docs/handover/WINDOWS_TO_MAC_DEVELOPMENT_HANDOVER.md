# Windows → MacBook development handover

Handover of day-to-day development of Customer Portal V2 from the Windows workstation
(`C:\Projects\Diji Projects\Customer Portal V2`) to a MacBook Air (Apple Silicon, M4) at
**`/Volumes/SD_APFS/Diji Projects/Customer Portal V2`**.

Last updated 2026-11-17, against the **v2.15.0** baseline. An earlier version of this document
(2026-11-16, v2.14.2 baseline) was written on the unmerged branch
`fix/uniform-effective-access-catalogue` (PR #91). This version replaces it.

Everything the Mac needs comes from GitHub, plus the secrets in §F.5, which you recreate yourself.
Nothing has to be copied from the Windows disk.

> **Scope:** repository, local development and handover only. No Azure deployment, BambooHR
> sync, DEV/UAT/PROD database change or new feature was made as part of this handover.

**Current baseline at a glance**

| Item | Value |
|---|---|
| Version | **2.15.0** (MINOR), on Dev, UAT and Prod |
| Release commit | `b0c74678895a35f92f648847b66100501a7469b0` (PR #92) |
| Release-record commit (`develop` tip) | `17a19508d36daf755d64c83cc18bfe20ee918758` |
| Release tags | `dev-2.15.0`, `uat-2.15.0`, `prod-2.15.0` (annotated, all → `b0c7467`) |
| Alembic head | **`u7b8c9d0e1f2`** |
| Next.js | 16.4.5 |
| Outstanding feature work | PR #91 `fix/uniform-effective-access-catalogue` @ `c4976c7` (open, not merged) |

---

## 1. Project overview

### Purpose
Customer Portal V2 replaces the legacy Power Pages/Dataverse Dijital Team customer portal.
It is built from scratch. Client users, Client Managers and Dijital Team staff (Diji CS / BP)
use it to see their assigned team, leave/TOIL, calendar and dashboard content. Portal
Administrators use a Management console for access, relationships, team assignments,
invitations, impersonation (View-As), BambooHR sync, content, data explorer and audit history.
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
App Insights. IaC is in [`infra/`](../../infra) (UAT/Prod; Dev was provisioned by hand). The full
service inventory and deployment history are in
[`docs/releases/ENVIRONMENT_RELEASES.md`](../releases/ENVIRONMENT_RELEASES.md).

### Technology stack

| Layer | Stack (as pinned in the repo at v2.15.0) |
|---|---|
| Frontend | Next.js **16.4.5** (exact pin), React 19.2.8, TypeScript 5, Tailwind CSS 4, `@azure/msal-browser` 5, `@floating-ui/dom` |
| Frontend tests | Vitest 4 + Testing Library + jsdom; Playwright 1.62 (e2e, local only) |
| Backend | Python ≥ 3.12 (CI and Azure use **3.13**), FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, APScheduler, `python-jose`, `azure-identity`, `azure-storage-blob`, `nh3` |
| Backend tests | pytest (+ pytest-asyncio), ruff, mypy |
| DB | SQLite locally/CI; Azure SQL via `mssql+pyodbc` + managed identity in Azure |
| CI | [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) is defined, but **no checks currently report on PRs** (see §5). Local validation is the gate |

### Code structure

```
apps/api/app/api/v1/     admin, calendar, dashboard, data_explorer, dev, invitations, leave, me, public_config, staff, version
apps/api/app/core/       config (settings + fail-closed env rules), db, auth / dev_auth
apps/api/app/services/   permissions (RBAC resolver), scope, impersonation/view_as_*, invitations + mail/, sync/,
                         derived_access*, audit*, entra_directory, scheduler, content_storage …
apps/api/app/integrations/bamboo/  BambooHR client, normalisation (incl. leave accrual metrics), upsert rules
apps/api/app/integrations/graph/   Microsoft Graph directory client
apps/api/app/repositories/         leave / leave_reads (balance snapshots), rbac, …
apps/api/scripts/        smoke_test, live_bamboo_sync, promote_portal_admin, cleanup/reconcile utilities
apps/api/tests/          ~150 files; tests/authorization/ is the authorization-matrix suite
database/migrations/     Alembic (script_location of apps/api/alembic.ini). Head: u7b8c9d0e1f2
database/seed/seed_dev.py  synthetic dev data (no real personal data)
apps/web/app/            routes: / (dashboard), /staff, /leave, /calendar, /admin, /help
apps/web/components/     AppShell, LeaveView, StaffTable, AdminView + components/admin/* (Management tabs), tours/help UI, ui/*
apps/web/lib/            api client, msal, config/build metadata, leaveDashboardMath, tours/, docs/ (in-app User Guide)
apps/web/__tests__/      Vitest unit/component tests;  apps/web/e2e/  Playwright specs
docs/                    architecture/, operations/, releases/, integrations/bamboohr/, qa/, handover/
```

Important modules and integrations:
- **RBAC.** `app/services/permissions.py` (`compute_permissions`, the single resolver) and the
  `require_permission` / `require_any_permission` dependencies. It has granular keys plus legacy
  keys (`access.manage`, `team_assignments.manage`) that existing holders keep but that can no
  longer be granted. See [`AUTHORIZATION_MATRIX.md`](../architecture/AUTHORIZATION_MATRIX.md).
- **Scope.** `app/services/scope.py`: which employees and clients a caller can see.
- **BambooHR sync.** Runs inside the API process at 00/06/12/18 UTC, with a DB lock (`sync_locks`)
  against overlapping runs. Manual runs (Management → Data Synchronization) also purge confirmed-inactive
  employees; scheduled runs skip the purge (`skipped_no_actor`).
- **Graph.** Entra directory match and invitation mail (`MAIL_TRANSPORT=null|graph`, policy-gated).
- **Dev identity selector.** With `ENVIRONMENT=dev`, the frontend can authenticate as any seeded user
  through `X-Dev-User-Email`. Only the backend can turn this on, and it can never be enabled on
  `azure-dev` / UAT / Prod.

---

## 2. Completed and released: v2.15.0

Released 2026-11-16 (UTC) to Dev, UAT and Prod from the same release commit. Verified from
Git history, `VERSION`, `RELEASE_MANIFEST`, the migration file and `ENVIRONMENT_RELEASES.md`.

| Area | What shipped | Where in the repo |
|---|---|---|
| **Leave & TOIL accruals** (backlog #2) | BambooHR's Accrued, Available, Scheduled, Adjustments and Effective-date metrics are persisted for Leave (4535) and TOIL (4526) on `leave_balance_snapshots`. They are returned on the existing scoped `/leave/team-balances` and `/staff/{id}/leave-balances` endpoints. Leave breakdown and Staff detail show Accrued, Taken, Scheduled, Current Balance and Available Balance. A blank value is NULL and renders as "—", never 0. Adjustments/Policy are not exposed | `integrations/bamboo/{normalize,source}.py`, `models/leave.py`, `repositories/leave*.py`, `schemas/leave.py`, `services/sync/stages.py`, `LeaveView.tsx`, `StaffTable.tsx` |
| **Hours/days presentation** (backlog #3) | All balances and leave taken are in hours (BambooHR's unit). Recent Requests shows Amount (hours), and the calendar span is labelled "Span (calendar days)". The KPI is average hours per request. The hidden ×8 days-to-hours conversion is removed | `lib/leaveDashboardMath.ts`, `LeaveView.tsx`, user-guide/tour text |
| **Security** | `next` 16.4.2 → **16.4.5** (exact pin) for GHSA-mfr8-8qww-v76h. `npm audit --omit=dev` reports 0 | `apps/web/package.json`, `package-lock.json` |
| **Migration** | `t6a7b8c9d0e1` → **`u7b8c9d0e1f2`**: five additive nullable columns, guarded, reversible, and offline-`--sql` safe for Azure SQL | `database/migrations/versions/u7b8c9d0e1f2_add_leave_balance_accrual_fields.py` |
| **Tests** | `test_leave_accrual_fields.py`, `test_migration_leave_balance_accrual_fields.py`, sync and bamboo-source cases, `LeaveView`/`StaffTable`/`leaveDashboardMath` tests | `apps/api/tests/…`, `apps/web/__tests__/…` |
| **Release docs** | `ENVIRONMENT_RELEASES.md` records the promotion: one API artifact on all three environments, per-environment web builds, migration rehearsed and then applied, manual syncs successful on all three | commit `17a1950` |

Version history for context: v2.14.0 product tours/Help (PR #88) → v2.14.1 Invitations
Send/Resend label fix → v2.14.2 pre-pentest hardening (PR #90, previous baseline, migration
`t6a7b8c9d0e1`) → **v2.15.0**.

---

## 3. Current verified `develop` state (2026-11-17)

| Check | Result |
|---|---|
| `origin/develop` | `17a19508d36daf755d64c83cc18bfe20ee918758` |
| Windows local `develop` | same SHA, 0 ahead / 0 behind |
| Release commit `b0c7467` an ancestor of `develop` | yes |
| Release-doc commit `17a1950` | is the `develop` tip |
| Tags `dev-2.15.0` / `uat-2.15.0` / `prod-2.15.0` | present on the remote, all peel to `b0c7467` |
| `alembic heads` | single head `u7b8c9d0e1f2` |
| `VERSION` / `RELEASE_MANIFEST` | `2.15.0`, `classification: minor`, `approved_major: false` |
| Windows working tree | clean. No stashes. One worktree (the canonical root) |

`main` (the reviewed release baseline) is behind `develop`, as it has been for several
releases. Fast-forwarding it is a separate owner decision (see `CONTRIBUTING.md`).

---

## 4. Outstanding work: Effective Access catalogue (PR #91)

**Branch:** `fix/uniform-effective-access-catalogue` @ `c4976c79aee522db31038e2dc4e6e460ff033773`
**PR:** https://github.com/IMWeeriyasinghe/Customer-Portal-V2/pull/91 (open, mergeable, not merged)

What it contains (commit `1afd0ad`, plus `c4976c7`, the earlier handover doc):
- **Frontend** (`EffectiveAccessPanel.tsx`): every user sees the same complete permission catalogue.
  Before, legacy cards appeared only for users who held them. A legacy card that can't be granted
  is disabled, carries a "Legacy · not newly grantable" badge, shows "Not historically held" when
  absent, and lists its replacement permissions. Holders can still revoke it.
- **Authorization fix** (`admin.py`): `GET /api/v1/admin/clients` now also accepts
  `access_relationships.view` / `.manage`, which matches its sibling Relationships endpoints. This **widens
  access**, but only to holders of the granular successor of `access.manage`. The reviewer must approve it
  explicitly. `/admin/users` is unchanged (a test asserts 403).
- **Tests:** 6 new backend tests and 2 new frontend tests. One assertion updated from 403 to 200.

### Relationship to `develop`
| Check | Result |
|---|---|
| Base | `232eff5` (the v2.14.2 docs commit) |
| Behind / ahead of `origin/develop` | **2 behind** (`b0c7467`, `17a1950`) / **2 ahead** |
| Overlap with the v2.15.0 files | **none.** v2.15.0 touched leave/staff/sync/next files; PR #91 touched Effective Access/admin files |
| `git merge-tree origin/develop origin/fix/uniform-effective-access-catalogue` | clean, no conflicts |
| Validation on the branch (Windows, 2026-11-16) | backend pytest 1425 passed; `tsc` clean; `eslint` 0 errors; vitest 39/40 files passed one at a time, 537/537; `AdminView.test.tsx` hangs (pre-existing, see §5) |

**Known merge interaction with this handover doc.** PR #91 *also* adds
`docs/handover/WINDOWS_TO_MAC_DEVELOPMENT_HANDOVER.md` (the older v2.14.2 version). This
document arrives on `develop` through a separate docs PR, so whichever PR merges second gets an
**add/add conflict on this one file only**. Recommended order: merge the docs PR first. When
merging #91 afterwards, resolve the conflict by keeping `develop`'s (newer) version of this file. All other
files in #91 merge cleanly.

### Before PR #91 can merge
1. Owner approval, including the `/admin/clients` access change.
2. Bring the branch up to date with `develop` (merge `develop` into it, or squash-merge on GitHub after
   resolving the doc conflict above). Re-run backend `pytest` and the Effective Access /
   Leave frontend tests on the result, because it then runs on top of migration `u7b8c9d0e1f2` and Next 16.4.5.
3. On release: **PATCH** bump to 2.15.1 (`VERSION`, `RELEASE_MANIFEST`,
   `python scripts/check_version.py --from-manifest --previous 2.15.0`), then Dev → UAT → Prod
   per `docs/releases/RELEASING.md`. No migration is involved.

---

## 5. Maintenance follow-ups

| # | Item | Notes |
|---|---|---|
| 1 | **Issue #93**: manual BambooHR sync shows "Could not reach the API" while the run succeeds | https://github.com/IMWeeriyasinghe/Customer-Portal-V2/issues/93. Existed before v2.15.0. `POST /admin/sync-runs` runs the ~1.5–2 min sync synchronously in one HTTP request, and `apiFetch` maps the dropped connection to `network_unavailable`. Suggested fix: return 202 with the run id and poll, or at least re-check the lock and latest run before re-enabling **Run Sync Now**. Until then: don't click again, and check `sync_runs` / `sync_locks` |
| 2 | **`AdminView.test.tsx` hangs** | A Relationships-tab test blocks the event loop, so the 15 s `testTimeout` never fires. Identical on the v2.14.2 baseline, so not caused by v2.15.0 or PR #91. Run vitest per file with a time cap rather than the full suite in one process. Needs its own fix PR |
| 3 | **Frontend vitest worker-pool instability on Windows** | Worker crashes/timeouts under memory pressure. Use `--pool=forks` and per-file runs. Check whether it reproduces on the Mac |
| 4 | **No CI checks on PRs** | The Actions workflow exists, but nothing reports on PRs, and branch protection needs GitHub Pro. Local validation is the gate. Restoring CI is a separate task |
| 5 | **Whole-tree ruff debt** | `ruff check .` reports ~60 E501/RUF100 in tests and scripts on `develop` (pre-existing). The CI ruff step would fail regardless. Separate cleanup PR. ESLint has 1 pre-existing warning (`AdminView.tsx` unused `clients`) |
| 6 | Operator authenticated browser QC | Still owed for several releases (`dev_auth_enabled=false` on Azure) |
| 7 | Deferred security items (v2.14.2) | No app-level rate limiting, no full CSP, backend transitive advisories not upgraded |
| 8 | Stale PRs #3, #4, #20 and local-only Windows branches | Triage separately. Don't push the old local branches "to include everything" |
| 9 | `main` behind `develop` | Owner decision to fast-forward through a reviewed PR |

---

## 6. MacBook setup and environment restoration

### 6.1 Required tools

| Tool | Version | Why |
|---|---|---|
| Xcode Command Line Tools | latest | git, compilers for native wheels |
| Homebrew | latest (`/opt/homebrew`, arm64) | package manager |
| Python | **3.13** (matches CI and Azure; ≥ 3.12 required) | API |
| Node.js | **20 LTS** (CI) or 22; npm ≥ 10 | web |
| GitHub CLI `gh` | latest | auth, PRs |
| ripgrep `rg` | latest | repo convention |
| Azure CLI `az`, `sqlcmd` | optional | operator/release work only |

```bash
xcode-select --install
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install python@3.13 node@20 gh ripgrep
echo 'export PATH="/opt/homebrew/opt/node@20/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
python3.13 --version && node --version && node -p process.arch     # expect arm64
```

### 6.2 External volume

- The project root is **`/Volumes/SD_APFS/Diji Projects/Customer Portal V2`**. Every Mac path below is
  under it. It contains spaces, so always quote it.
- The volume must be **APFS**, not exFAT. exFAT has no symlinks or Unix permissions, and both
  `node_modules/.bin` and the venv need them. Check with
  `diskutil info /Volumes/SD_APFS | grep Personality`.
- Mount the volume before opening the project. Venvs store absolute paths, so if the volume name
  changes, recreate `apps/api/.venv`.
- An *APFS (Case-sensitive)* volume behaves like CI/Linux, which is fine.

### 6.3 Authenticate, clone, check out `develop`, verify

```bash
gh auth login                          # GitHub.com → HTTPS → login with browser
gh auth setup-git                      # lets git use the gh credential for the private repo

mkdir -p "/Volumes/SD_APFS/Diji Projects"
cd "/Volumes/SD_APFS/Diji Projects"
git clone https://github.com/IMWeeriyasinghe/Customer-Portal-V2.git "Customer Portal V2"
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2"
git config core.autocrlf input         # LF in the repo; never commit CRLF from the Mac

git switch develop
git fetch origin --tags
git rev-parse HEAD                     # must equal: git rev-parse origin/develop
git log --oneline -3                   # expect 17a1950 docs(releases)… / b0c7467 feat(leave)… (or newer)
cat VERSION                            # 2.15.0
git rev-parse 'prod-2.15.0^{commit}'   # b0c74678895a35f92f648847b66100501a7469b0
git tag -l '*2.15.0'                   # dev-2.15.0 prod-2.15.0 uat-2.15.0

# outstanding feature branch: inspect it, don't switch to it for daily work
git ls-remote origin refs/heads/fix/uniform-effective-access-catalogue   # c4976c79aee5…
git rev-list --left-right --count origin/develop...origin/fix/uniform-effective-access-catalogue   # "2 2" at handover
gh pr view 91
```

Once this handover doc PR is merged, `git log --oneline -3` shows its commit on top of `17a1950`.

### 6.4 Backend dependencies

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api"
python3.13 -m venv .venv
source .venv/bin/activate              # Windows used .venv\Scripts\activate
pip install --upgrade pip
pip install -e ".[dev]"
```

`pyodbc` is deliberately skipped on macOS (`pyproject.toml`: `sys_platform != 'darwin'`). The local
API runs on SQLite, and it cannot (and does not need to) reach Azure SQL. For operator SQL work,
use `sqlcmd --authentication-method ActiveDirectoryAzCli`. Accessing Azure SQL from a new machine also
needs a temporary firewall rule, which is an explicit owner decision.

### 6.5 Frontend dependencies

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/web"
npm ci                                 # always fresh — never copy node_modules from Windows
```

`node_modules` holds platform-native binaries (Next SWC, Tailwind oxide, lightningcss, sharp). The
Windows x64 builds do not run on Apple Silicon.

### 6.6 Local configuration (recreate, never copy over)

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2"
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env.local
```

`apps/api/.env`:

| Variable | Local value / source |
|---|---|
| `ENVIRONMENT` | `dev` (turns on the dev identity selector) |
| `DATABASE_URL` | `sqlite:///./dev.db` |
| `ALLOWED_ORIGINS` | `http://localhost:3000` |
| `ENTRA_*` (6 vars) | optional locally. Use the Dev app-registration values (not secrets) only to test real Entra sign-in |
| `BAMBOO_COMPANY_DOMAIN`, `BAMBOO_API_KEY` | **secret.** Only for `scripts/live_bamboo_sync.py`. Get it from the password manager or Key Vault (`kv-dt-next-portal-dev`), not from the Windows file |
| `ENABLE_BAMBOO_SYNC_WRITES` | `false` (default) |

`apps/web/.env.local`:

| Variable | Local value |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8010`. It must match the API port below |
| `NEXT_PUBLIC_ENTRA_TENANT_ID` / `_CLIENT_ID` / `_API_SCOPE` | optional locally |

```bash
sed -i '' 's#^NEXT_PUBLIC_API_BASE_URL=.*#NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8010#' apps/web/.env.local
```

Keep `.env.local` out of any `next build` for Azure. `next.config.ts` fails a production build
on a loopback API origin unless `ALLOW_LOCAL_API_ORIGIN=true`.

### 6.7 Synthetic local database (at head `u7b8c9d0e1f2`)

```bash
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api" && source .venv/bin/activate
python -m alembic upgrade head               # creates apps/api/dev.db
python -m alembic current                    # u7b8c9d0e1f2 (head)
python ../../database/seed/seed_dev.py       # synthetic users/clients/employees/announcements
```

Note: the seed doesn't fill the new v2.15.0 accrual columns (they arrive from a BambooHR sync),
so the Leave screens locally show "—" for Accrued/Available/Scheduled. This is correct behaviour for
NULL source values. The automated tests cover the populated cases.

### 6.8 Start the backend and frontend

```bash
# terminal 1 — API
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api" && source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8010
#   curl http://127.0.0.1:8010/health/ready   → {"status":"ok","checks":{"database":"ok"}}
#   curl http://127.0.0.1:8010/api/v1/version → "migration":"u7b8c9d0e1f2"

# terminal 2 — web
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/web" && npm run dev     # http://localhost:3000
```

In the browser, use the DEV MODE identity selector to pick a seeded persona (for example, Portal Admin).

### 6.9 Targeted validation

```bash
# backend — v2.15.0 leave work + authorization smoke
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/api" && source .venv/bin/activate
python -m alembic heads                                            # exactly one: u7b8c9d0e1f2
# run these as two separate invocations: mixing tests/authorization/* with top-level test
# files in one hand-picked pytest command causes fixture-setup errors (the full suite is fine)
python -m pytest -q tests/authorization/test_leave_accrual_fields.py tests/authorization/test_matrix.py
python -m pytest -q tests/test_migration_leave_balance_accrual_fields.py \
  tests/test_bamboo_source.py tests/integration/test_sync.py
#   Windows reference (develop @ 17a1950, 2026-11-17): 17 passed / 27 passed
python -m pytest -q                                                # full suite (~10 min)

# frontend — leave/staff + Effective Access, per file
cd "/Volumes/SD_APFS/Diji Projects/Customer Portal V2/apps/web"
for f in LeaveView StaffTable leaveDashboardMath EffectiveAccessPanel; do
  ls __tests__/$f.test.* >/dev/null 2>&1 && npx vitest run --pool=forks __tests__/$f.test.*
done
npx tsc --noEmit
npx eslint .                                                       # 0 errors (1 known warning)
```

Leave `AdminView.test.tsx` out of the default run (it hangs, see §5 item 2). If you run it, use a
cap such as `timeout 300 npx vitest run --pool=forks __tests__/AdminView.test.tsx`
(`brew install coreutils` provides `gtimeout` if `timeout` is missing).

### 6.10 What is not in Git, and whether to transfer it

| Windows path | What it is | Transfer? |
|---|---|---|
| `apps/api/.env`, `apps/web/.env.local` | config + **BambooHR API key** | **No.** Recreate per §6.6 |
| `apps/api/dev.db` (+ `dev.db.bak*`) | synthetic seed DB | **No.** Recreate per §6.7 |
| `apps/api/data/dev-live.db` (+ `.bak*`) | local copy of **real BambooHR employee data (PII)** | **No. Don't copy by SSD.** If needed, recreate with `scripts/live_bamboo_sync.py --migrate-only`, then `--live` (needs the Bamboo key) |
| `apps/api/data/media/announcements/*.png` | throwaway images uploaded during local testing | **No.** |
| `docs/handover/*.pdf/.html/.docx`, `docs/releases/Customer_Portal_V2_*.pdf` | generated renders (ignored by design) | Optional. They can be regenerated from the tracked Markdown |
| `node_modules/`, `.venv/`, `.next/`, caches, logs, `.claude/` | build output / machine-specific | **Never.** |

**No manual SSD transfer is required.** No production database or credential leaves Windows.

### 6.11 Authentication

- Locally: the DEV MODE selector (`ENVIRONMENT=dev`), with no Entra needed.
- Real Entra locally (optional): Dev registration values on both sides, with `http://localhost:3000`
  registered as an SPA redirect URI (an admin change, not part of this handover).
- Graph runs on Azure under the App Service managed identity. No Graph secret exists to transfer.

---

## 7. Windows ↔ Mac Git synchronization workflow

- **GitHub is the only sync channel.** Never move work by copying folders, zips or SSD.
- Daily work: `git switch develop && git pull --ff-only`, then `git switch -c fix/<slug>` or
  `feature/<slug>`. Push the branch, open a PR into `develop`, and merge only with owner approval.
  **No direct pushes to `develop` or `main`.**
- Before switching machines: commit, `git push`, and check that `git status -sb` shows no `ahead`.
  On the other machine: `git fetch --prune --tags && git switch <branch> && git pull --ff-only`.
- To continue PR #91 on the Mac: `git switch fix/uniform-effective-access-catalogue`, then
  `git merge origin/develop` (resolve only the handover-doc add/add conflict in favour of `develop`'s
  version), re-test, and push. Don't rebase or force-push a branch that is already published.
- Line endings: `core.autocrlf=true` on Windows, `input` on the Mac. Shell scripts and Dockerfiles
  are LF in the index.
- Case sensitivity: Azure/Linux and CI are case-sensitive. Keep import paths matching file-name case.
- If the Windows box stays in use, treat it as just another clone: fetch before you start, and don't
  let both machines hold unpushed work on the same branch.
- Never: `git reset --hard`, `git clean -fd`, `git push --force`, or committing `.env`, `*.db`, `*.har` or backups
  (`AGENTS.md`).

### Conventions and key decisions (unchanged)
- `AGENTS.md` and `CONTRIBUTING.md` are binding. PATCH and MINOR bumps can be applied automatically;
  **MAJOR needs Madushanka's explicit approval**.
- One RBAC resolver. The backend is authoritative, and the frontend only hides controls.
- Migrations are applied by an operator, never on startup. Exactly one Alembic head. They must work in
  both SQLite and Azure SQL (`op.batch_alter_table`, guard live-schema inspection with
  `context.is_offline_mode()` so `alembic upgrade --sql` works). A `downgrade()` that cannot be
  reversed raises `RuntimeError`.
- Build once, promote the same commit: one API artifact on all environments, the web app rebuilt per
  environment. Record every deploy in `ENVIRONMENT_RELEASES.md`.

---

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `git clone` asks for a password / 403 | run `gh auth login` and then `gh auth setup-git`. The repo is private |
| `ModuleNotFoundError: app` when running scripts | run from `apps/api` with the venv active. Script docstrings show Windows `.venv/Scripts/python.exe`; on the Mac use `.venv/bin/python` |
| API refuses to start: "sqlite is not permitted…" | set `ENVIRONMENT=dev` in `apps/api/.env` |
| `/health/ready` fails, or `no such column … accrued…` | local DB is behind. Run `python -m alembic upgrade head` (or delete `dev.db` and reseed) |
| Leave screen shows "—" for accruals | expected on synthetic data (NULL source values) |
| Web shows "Sign-in is not configured" | normal without Entra vars, unless the API runs with `ENVIRONMENT=dev`. Then the DEV MODE selector appears. Check `NEXT_PUBLIC_API_BASE_URL` |
| Browser CORS errors | add the web origin to `ALLOWED_ORIGINS` and restart the API |
| `next build` fails on the API origin | loopback URL in `.env.local` during a prod build. Use real values or `ALLOW_LOCAL_API_ORIGIN=true` locally |
| `next build` fails with a security advisory | Next's build-time check treats known advisories as fatal. Stay on the pinned `next` (16.4.5 or later) |
| Entra `AADSTS50011` | `http://localhost:3000` is not a redirect URI on the Dev SPA registration |
| 401 with a real token | `ENTRA_ACCEPTED_AUDIENCES` must include the bare API client-id GUID, and `ENTRA_ALLOWED_ISSUERS` both the v1 and v2 issuers |
| Native module errors (SWC, lightningcss, oxide) | `rm -rf node_modules && npm ci` |
| `node -p process.arch` prints `x64` | Rosetta Homebrew/Node. Reinstall under `/opt/homebrew` |
| `npm ci` or venv fails on the external volume | volume is exFAT. Reformat it as APFS or use an internal-disk path |
| Port 8010/3000 in use | `lsof -i :8010`, then kill the process, or change the port in both places |
| vitest hangs | `AdminView.test.tsx` (known). Run per file with a time cap |
| Manual sync shows "Could not reach the API" | issue #93. The run usually succeeds; don't re-click |

---

## 9. Mac migration checklist

- [ ] `/Volumes/SD_APFS` mounted and APFS. Tools installed. `node -p process.arch` → `arm64`
- [ ] `gh auth status` OK. Repo cloned to `/Volumes/SD_APFS/Diji Projects/Customer Portal V2`
- [ ] On `develop`. `git rev-parse HEAD` = `git rev-parse origin/develop` (`17a1950` or a newer approved commit)
- [ ] Tags fetched. `prod-2.15.0` → `b0c7467`. `VERSION` = `2.15.0`
- [ ] `fix/uniform-effective-access-catalogue` visible on the remote at `c4976c7`. PR #91 open
- [ ] `apps/api/.venv` created. `pip install -e ".[dev]"` OK
- [ ] `npm ci` OK
- [ ] `.env` / `.env.local` recreated from the templates (no Windows copy, no production credentials)
- [ ] `alembic upgrade head` → `alembic current` = `u7b8c9d0e1f2`. `seed_dev.py` ran
- [ ] API `/health/ready` ok. `/api/v1/version` shows migration `u7b8c9d0e1f2`
- [ ] Web up at `http://localhost:3000`. DEV MODE selector → Portal Admin → `/admin` loads. `/leave` loads
- [ ] Targeted backend tests (§6.9) pass. `tsc` clean. `eslint` 0 errors. Leave/Staff/EffectiveAccess vitest pass
- [ ] (optional) Full `pytest -q` passes
- [ ] Round trip: push a trivial commit on a scratch branch, see it on GitHub, then delete the scratch branch
