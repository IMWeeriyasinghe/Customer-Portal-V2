# Repository Inventory (Gate 0)

Date: 2026-08-18

## New project

- Root: `C:\Projects\Diji Projects\Customer Portal V2`
- State at Gate 0 start: empty except `FLOW.md`.
- Git: not a repository at Gate 0 start; initialized during Gate 1 (`git init`).

### Actual structure as of Gate 6 (matches the FLOW.md §11 target, adapted — no `diji-customer-portal/` wrapper directory was needed)

```
apps/web/          Next.js 16 (App Router, TypeScript, Tailwind) — apps/web/README.md is create-next-app's own boilerplate readme, not authoritative; see root README.md
apps/api/           FastAPI (Python 3.12, SQLAlchemy 2.x, Alembic) — see apps/api/pyproject.toml
database/migrations/  Alembic (script_location target from apps/api/alembic.ini)
database/seed/         database/seed/seed_dev.py — synthetic dev/test data only
docs/                This inventory, UI_PARITY, AUTHORIZATION_MATRIX, API, DEPLOYMENT_RUNBOOK, DATA_MIGRATION_RECONCILIATION, DELIVERY_STATUS
```

### Run commands (verified working — see root README.md for full detail)

- Backend install: `cd apps/api && python -m venv .venv && .venv/Scripts/activate && pip install -e ".[dev]"`
- Backend migrate: `cd apps/api && python -m alembic upgrade head`
- Backend seed: `python database/seed/seed_dev.py` (from repo root, using `apps/api/.venv`'s Python)
- Backend run: `cd apps/api && python -m uvicorn app.main:app --reload`
- Backend test: `cd apps/api && python -m pytest` (60 passing as of Gate 5)
- Backend lint: `cd apps/api && python -m ruff check app`
- Frontend install/dev/build/test/lint: `cd apps/web && npm install && npm run dev|build|test|lint`

### Reuse/discard findings, confirmed through implementation (supersedes the Gate 0-only guesses below)

- BambooHR client (auth, pagination, retry/backoff) and normalization rules (alias/label/normalized field matching, safe client resolution, never-overwrite-blank) were re-implemented as new, independently tested code in `apps/api/app/integrations/bamboo/` — not copy-pasted from the legacy repo, per FLOW.md §7.
- Dataverse persistence, `ds_*` entities, and `msal`-based Dataverse token auth were not ported at all — replaced by SQLAlchemy/Alembic against Azure SQL (dev: SQLite).
- The legacy frontend's branding tokens (`dt.global-tokens.css`) were ported verbatim into `apps/web/app/globals.css`.
- The legacy `dt.assignedstaff.js` interaction pattern (search/filter/sort/pagination/detail-drawer) was re-implemented in React (`apps/web/components/StaffTable.tsx`) with the scope boundary moved server-side (FLOW.md §4 rule 7) — client-side dedupe/bench-suppression logic was not ported since Gate 3's idempotent sync fixes the underlying data issue at the source instead.

## Legacy reference #1 — Power Pages frontend

- Path: `C:\Projects\Diji Projects\Customer Portal\DijiCustomerPortal\diji-customer-portal---diji-customer-portal-dev\`
- Type: Power Pages (Dataverse-backed) YAML solution export. Not a runnable standalone app — no package manager, no build/run commands; it is deployed via the Power Platform CLI/solution import, not locally executable.
- Structure actually present: `web-pages/`, `web-templates/`, `web-files/` (CSS/JS/images), `table-permissions/`, `page-templates/`, plus root solution files (`website.yml`, `webrole.yml`, `sitemarker.yml`, `webpagerule.yml`, `websiteaccess.yml`, `websitelanguage.yml`, `publishingstate.yml`, `botconsumer.yml`).
- Top-level web pages: `Home`, `Admin`, `Profile`, `Search`, `Access-Denied`, `Page-Not-Found`.
- Web templates (rendered as `<section id="...">` tabs inside `Home`, confirmed via JS `getElementById` lookups and explicit "Keeps #Dashboard tab compatibility" comments): `Dashboard`, `AssignedStaff`, `Leave`, `Calendar`, `Certifications`, `ShiftTimes`, `FAQs`, `Resources`, `Admin`, plus shared partials `header`, `footer`, `breadcrumbs`, `pagination`, `page-header`, `pages-breadcrumb`, `page-copy`, `search-results`, `languages-dropdown`, `default-studio-template`, `power-virtual-agents`, `layout-2-column-wide-left`.
- Several web templates (`Leave`, `Calendar`, `Certifications`, `ShiftTimes`, `FAQs`, `Resources`) have only a bare `adx_name`/`adx_webtemplateid` YAML stub in this clone — no exported `.source.html`. Their markup exists only in the live Dataverse environment; findings on their behavior are inferred from the paired `dt.<tab>.js`/`dt.<tab>.css` web files only. This is a genuine evidence gap, recorded as a blocker for full parity on those specific tabs (see `docs/releases/DELIVERY_STATUS.md`).
- Branding source of truth: `web-files/dt.global-tokens.css` (spacing/radius/shadow/typography scale, brand red→orange gradient `#c81e1e → #f97316 → #fb923c`), plus per-tab stylesheets `dt.dashboard.css`, `dt.assignedstaff.css`, `dt.leave.css`, `dt.calendar.css`, `dt.certifications.css`, `dt.shifttimes.css`, `dt.faq.css`, `dt.resources.css`, `theme.css`, `portalbasictheme.css`.
- Roles/authorization evidence: `table-permissions/*.tablepermission.yml` bind Dataverse entities (`ds_clientuserassignment`, `ds_portalroleassignment` via Contact `ds_isportaladmin`, `ds_bambooemployeedirectory`, `ds_clientdirectory`, `ds_leavebalancesnapshot`, `ds_leavetimeofftypes`, `ds_portaluserpreassignments`, Contact) to a web role GUID — corroborates FLOW.md §5's role model as the real production authorization surface.
- Reusable: branding tokens, page/tab hierarchy, interaction patterns (search/filter/sort/pagination/detail-drawer on Assigned Staff; hero+news feed on Dashboard; KPI/table pattern on Leave MI).
- Not reusable / to discard: Liquid/FetchXML syntax itself, Dataverse entity/table-permission model, any client-side impersonation pattern (see Leave tab finding below).

## Legacy reference #2 — FastAPI/BambooHR→Dataverse sync service

- Path: `C:\Projects\Diji Projects\Customer Portal\bamboo-leave-balance-parity-py-project-dev\`
- Type: standalone FastAPI app, Python, `venv/` present (already provisioned), entrypoint `app/main.py`.
- Key modules: `app/sync_employees.py`, `app/sync_clients.py`, `app/sync_leave_balances.py`, `app/sync_leave_types.py`, `app/sync_employee_client_assignments.py`, `app/sync_time_off_requests.py`, `app/orchestrator.py` (calls the six sync modules in dependency order: leave types → clients → employees → employee-client assignments → leave balances → time-off requests), `app/supervisor_eid_sync.py`, `app/portal_access_pipeline.py`, `app/portal_access_reconciliation.py`, `app/portal_preassignment.py`, `app/portal_access_runner.py`, `app/graph_identity_verification.py`, `app/email_notifier.py`, `app/utils.py`, `app/config.py` (empty in this clone).
- Dependencies observed via imports: `fastapi`, `pandas`, `requests`, `msal` (Dataverse client-credentials auth), `python-dotenv`.
- Run command: not documented in this clone (no README/requirements.txt read at Gate 0); `app/main.py` is a standard FastAPI app (`uvicorn app.main:app`), but exact install/run steps are unconfirmed — recorded as a blocker if live execution of the legacy service is ever needed (not required for this project, since only its *logic* is being selectively ported, per FLOW.md §7).
- BambooHR integration (reusable *logic*, re-implemented as new tested code, not copy-pasted): HTTP Basic auth (API key as username), `/employees` cursor pagination, `/employees/directory`, `/reports/custom` with alias/label/normalized field-name fallback matching (`bamboo_get_value`), per-employee `Client Details` table read (`/employees/{id}/tables/customWorkPattern`) as the authoritative current-client source (documented fix for a real bug where Department-only employees, e.g. "Internal Bench", never got a client in the old flattened-report approach), retry/backoff for supervisor-EID lookups.
- Graph integration (reusable *rules*): `app/graph_identity_verification.py` — issuer/tenant allow-listing, duplicate/conflicting-identity exclusion (never guess a winner), Member vs Guest email resolution (reject `#EXT#` UPNs, ambiguous multi-`otherMails` guests → Failed not Verified), transient-error vs authoritative-disabled/deleted state separation.
- Persistence layer (Dataverse OData, `ds_*` entities, `msal` client-credentials tokens) is legacy-only — will NOT be ported, per FLOW.md §7. New project uses SQLAlchemy/Alembic against Azure SQL instead.
- Explicit anti-patterns found, flagged as "do not port": `SYNC_API_KEY` fails OPEN when unset (`app/main.py:validate_api_key`); filesystem lock files (`output/*.lock`) as production coordination; Leave tab's admin "impersonate a client" via `?dtClient=<guid>` query string + `localStorage` (found in `dt.leave.js`, the legacy frontend, not this backend, but noted here since it's the same class of issue FLOW.md §5 forbids); a live Power Automate flow invoke URL (including its SAS-style signature) hardcoded in `dt.calendar.js`.
- Tests: not inspected at Gate 0 (time-boxed); Gate 3 will add new fixture-based tests rather than relying on any existing legacy test suite.

## Gaps / blockers carried into DELIVERY_STATUS.md

1. No exported markup for the Leave, Calendar, Certifications, ShiftTimes, FAQs, Resources tabs — only JS/CSS evidence. Leave is P0 (rebuilt from the JS behavior + FLOW.md's own leave-balance/leave-request requirements); the other five are deferred pending business approval (see page-parity matrix in the approved plan).
2. Legacy FastAPI service's exact install/run commands unconfirmed (no README/requirements.txt reviewed) — not a blocker for this project since only logic patterns are ported, not the running service itself.
3. Calendar tab depends on an external Power Automate flow with a hardcoded invoke URL — any future Calendar rebuild needs a real decision on re-plumbing that integration, not a copy of the existing URL/secret.
