<!--
Customer Portal V2 — End-to-End System Reference (Technical Handover)
Source of truth: this Markdown file. PDF/HTML copies are generated (see §15.6).
Every technical claim below is derived from the develop branch implementation
inspected on 2026-09-02. Items that could not be verified are marked
"Unknown — requires verification".
-->

# Customer Portal V2 — End-to-End System Reference

**Technical Handover / Authoritative System Reference**

---

## Document control

| Field | Value |
|---|---|
| Document title | Customer Portal V2 — End-to-End System Reference |
| Product | Diji Customer Portal (Customer Portal V2) |
| Document type | Technical handover / authoritative system reference. This is the canonical `docs/TECHNICAL_HANDOVER.md` and supersedes the short handover drafted on the `docs/release-handover` branch. |
| Status | **Distribution ready** |
| Version | 2.0 |
| Issue date | 2026-09-02 |
| Derived from | Git branch `develop` @ merge commit `f5e5579` (application code identical to release tag baseline `8688fe9`) |
| Prepared by | Portal engineering |
| Intended readers | New application developers, support engineers, solution architects, security reviewers, deployment engineers |
| Companion documents | `docs/RELEASE_NOTES.md` and `docs/HANDOVER_EMAIL.md` (delivered on the `docs/release-handover` branch), `docs/ENVIRONMENT_RELEASES.md` (living per-environment record — the single source of truth for "what is deployed where"), `docs/CUSTOM_DOMAIN_SETUP.md`, `docs/USER_MANUAL.md` (companion; delivered on the `docs/user-manual` branch, PR #3), `docs/DEPLOYMENT_WORKFLOW.md`, `docs/DEPLOYMENT_RUNBOOK.md`, `CONTRIBUTING.md`, `AGENTS.md`, `FLOW.md` |

### Approval & ownership

| Role | Owner | Notes |
|---|---|---|
| System owner (business) | Unknown — requires assignment |
| Technical owner (engineering) | Unknown — requires assignment (git history author: "Madushanka Weeriyasinghe") |
| Support owner (first-line) | Unknown — requires assignment |
| Deployment authority | Unknown — requires assignment. Deployments are manual (see §15); to date they have used a dedicated non-interactive Azure service account with Contributor at subscription scope (**not** able to create role assignments). |
| Database owner | Unknown — requires assignment. Each environment's Azure SQL AAD administrator is that same dedicated service account. |
| Entra (app registration) owner | Unknown — requires assignment. Six app registrations exist (frontend + API × Dev/UAT/Prod). |
| DNS owner | Cloudflare zone `dijitalteam.com` — administrator Unknown — requires assignment. |
| BambooHR integration owner | Unknown — requires assignment. One BambooHR company account (`dijitalteam`) is shared across all environments. |
| Documentation owner | Portal engineering |

### Revision history

| Version | Date | Author | Summary |
|---|---|---|---|
| 1.0 (Draft) | 2026-09-02 | Portal engineering | Initial short technical handover drafted on the `docs/release-handover` branch (environments, deploy recipe, migration failure mode, feature-flag table, known issues). Not merged to `develop`; superseded by v2.0. |
| 2.0 | 2026-09-02 | Portal engineering | Full rewrite as the end-to-end system reference: application architecture, frontend screen map, complete API inventory, data dictionary + ER model, migration architecture, business-logic reference, RBAC model, Portal Admin & View-As, BambooHR synchronization, security & trust boundaries, infrastructure topology, configuration reference, CI/CD, testing, observability, backup/recovery, developer onboarding, maintenance guidance, known limitations, ownership checklist, appendices. 15 Mermaid diagrams D1–D15 (the D6 ER model is drawn as three domain diagrams D6a–D6c for A4 readability, so 17 rendered figures). |

---

## Table of contents

1. [Executive technical overview](#1-executive-technical-overview)
2. [System context](#2-system-context)
3. [Application architecture](#3-application-architecture)
4. [Frontend architecture and screen map](#4-frontend-architecture-and-screen-map)
5. [Backend architecture and API reference](#5-backend-architecture-and-api-reference)
6. [Data architecture](#6-data-architecture)
7. [Migration architecture](#7-migration-architecture)
8. [Business logic](#8-business-logic)
9. [Role-based access control](#9-role-based-access-control)
10. [Portal Admin architecture](#10-portal-admin-architecture)
11. [BambooHR synchronization](#11-bamboohr-synchronization)
12. [Authentication and security](#12-authentication-and-security)
13. [Infrastructure and environment topology](#13-infrastructure-and-environment-topology)
14. [Configuration reference](#14-configuration-reference)
15. [CI/CD and release management](#15-cicd-and-release-management)
16. [Testing and quality assurance](#16-testing-and-quality-assurance)
17. [Observability and support](#17-observability-and-support)
18. [Backup, recovery and rollback](#18-backup-recovery-and-rollback)
19. [Developer onboarding](#19-developer-onboarding)
20. [Maintenance and extension guidance](#20-maintenance-and-extension-guidance)
21. [Known limitations and technical debt](#21-known-limitations-and-technical-debt)
22. [Ownership and handover checklist](#22-ownership-and-handover-checklist)
23. [Appendices](#23-appendices)

### Diagram index

| # | Diagram | Section |
|---|---|---|
| D1 | System-context (actors, external systems, trust boundaries) | §2 |
| D2 | Application / container architecture | §3 |
| D3 | Request / data flow (browser → frontend → API → DB / external) | §3 |
| D4 | Frontend navigation / screen map | §4 |
| D5 | Deployment topology (Dev / UAT / Prod) | §13 |
| D6 | Database entity-relationship model — D6a identity & access, D6b client/employee/assignment, D6c leave/content/operations | §6 |
| D7 | Authentication sequence (Entra sign-in → API call) | §12 |
| D8 | Authorization / access-decision workflow | §9 |
| D9 | Access-scope derivation workflow | §9 |
| D10 | View-As activation and exit workflow | §10 |
| D11 | BambooHR scheduled synchronization sequence | §11 |
| D12 | Employee synchronization business workflow | §11 |
| D13 | CI/CD and promotion workflow | §15 |
| D14 | Migration lifecycle | §7 |
| D15 | Incident / rollback decision flow | §18 |

### Table index

| Table | Section |
|---|---|
| Actors and external dependencies | §2 |
| Repository / module map | §3 |
| Route inventory (frontend) | §4 |
| API inventory (backend) | §5 |
| Data dictionary (all application tables) | §6 |
| Migration chain | §7 |
| Access matrix (capability × role) | §9 |
| BambooHR field mapping | §11 |
| Synchronization failure modes and recovery | §11 |
| Environment comparison | §13 |
| Configuration responsibility matrix | §13 |
| Environment variable reference | §14 |
| Release-test matrix | §16 |
| Troubleshooting table | §17 |
| Known limitations / technical debt | §21 |
| Handover checklist | §22 |

### Conventions and glossary pointer

Repository paths are given relative to the repo root (e.g. `apps/api/app/services/scope.py`). A full glossary is in [§23.1](#231-glossary). Where this document says a value is "verified", it was read directly from source code, a migration, a test, an infrastructure file, or live deployment evidence gathered during the 2026-08/09 release work recorded in `docs/ENVIRONMENT_RELEASES.md`.

---

## 1. Executive technical overview

### 1.1 Business purpose

Customer Portal V2 is Dijital Team's self-service web application for viewing **staffing, leave, and organisational information** about the people assigned to a client account or internal team. It is a **read-mostly reporting portal** layered on top of BambooHR (the HR system of record): it presents a scoped, role-appropriate view of employee, client, assignment, and leave data that has been synchronised into its own database, plus a small amount of portal-native editorial content (Dashboard news) and administration tooling.

It replaces a legacy portal ("V1", referenced throughout the code and `docs/` as "legacy"); parity with that legacy behaviour is a recurring design constraint (see `docs/CORE_UI_PARITY.md`, `docs/UI_PARITY.md`, `docs/CALENDAR_PARITY.md`).

### 1.2 User groups supported

| Group | How identified | What they get |
|---|---|---|
| Standard portal user (Client User) | `user_client_assignments` row, `assignment_type = CLIENT_USER`, `status = ACTIVE` | Current employees of the assigned client(s), their leave, calendar |
| Client Manager | `user_client_assignments` row, `assignment_type = CLIENT_MANAGER` (scope `CLIENT_WIDE` or `TEAM_SCOPED`) | Employees of the managed client(s); team-scoped managers see only an explicit team list |
| Business Partner | **Derived** — no assignment row. `Employee.manager_email` (BambooHR "Reports To") equals the user's verified login email → a materialised `derived_access_grants` row of kind `BUSINESS_PARTNER` | Employee-level visibility of their reports **only** — never those employees' client context or co-workers |
| Diji CS user | `user_client_assignments` row, `assignment_type = DIJI_CS`, `status = ACTIVE` | Current employees of the assigned client(s); an internal Dijital Team role, unaffected by the internal-bench visibility boundary |
| Portal Administrator | `users.is_portal_admin = true` (a single global boolean, not client-scoped) | Global read access, the Admin area, and controlled View-As |
| Authenticated with no relationship | A `users` row exists (provisioned on first Entra login) but no active relationship | Empty scope — a normal, fail-closed state, not an error |

A person can hold several relationships at once (e.g. Client User for one client, Business Partner for a reporting line at another); the scope calculator unions every active contribution.

### 1.3 Principal capabilities

- **Dashboard** — summary metric cards (scoped counts) + portal-wide "News & Updates" (an auto-advancing featured story carousel with manual controls, plus a "Latest" list). Announcements are admin-managed portal content, not per-client data.
- **Assigned Team** (`/staff`) — searchable, client-filterable list of visible employees; per-employee detail panel (job title, client relationship(s), managers, "future starter" indicator, photo proxied through the API).
- **Leave** — bulk team leave balances and recent leave requests (default 90-day window, "load full history" opt-in). **View-only** — the portal never writes leave.
- **Calendar** — public-holiday calendar (Sri Lanka feed by default), identical for every user.
- **Portal Admin area** (`/admin`) — user & relationship management, pre-assignments, derived-access grants/suppressions, Dashboard content (announcements) CRUD, audit log & timeline, a read-only Data Explorer, BambooHR synchronisation controls & history, and **View-As** (impersonation) including a pre-login "prospective" preview.

### 1.4 Current release state

| Aspect | State (verified) |
|---|---|
| Authoritative application commit | `8688fe9` (tags `dev-2026-08-30`, `uat-2026-08-30`, `prod-2026-08-30` all point here). `develop` @ `f5e5579` carries only docs commits on top; the application tree is byte-identical. |
| Alembic migration head | `e2f3a4b5c6d7` (single head; 20 migrations total) |
| Environments live | Dev, UAT, Production — all on the same application build, each at Alembic head `e2f3a4b5c6d7` |
| Custom domains | `customerportal.dijitalteam.com` (Prod), `customerportal-uat.dijitalteam.com`, `customerportal-dev.dijitalteam.com` — bound, HTTPS via free App Service Managed Certificates, verified 2026-09-01 |
| Derived Business-Partner / Client-Manager access | Feature deployed everywhere; **enabled only in Dev**; **dormant** in UAT and Production (the three `DERIVED_ACCESS_*` flags are unset → `false`) pending a scheduled enablement decision |
| BambooHR sync | Scheduler enabled and live-writing in all three environments (`BAMBOO_SYNC_SCHEDULER_ENABLED = true`, `ENABLE_BAMBOO_SYNC_WRITES = true`) |
| Automated CD | None — every deployment is a manual, out-of-band step (see §15) |

### 1.5 Relationship between Dev, UAT and Production

All three run the **same application code** and the **same schema version**. They differ only by:

- **Configuration** — environment name, per-environment Entra app registrations, per-environment origins/URLs, per-environment Azure resources (SQL, storage, Key Vault), and the `DERIVED_ACCESS_*` feature flags (on in Dev only).
- **Data** — each environment has its own database and its own BambooHR-synced data.
- **Provisioning method** — Dev was hand-provisioned (no Bicep parameter file); UAT and Production are described by `infra/main.uat.bicepparam` / `infra/main.prod.bicepparam`.
- **SQL tier** — Dev uses the Azure SQL free offer (`useFreeLimit=true`, `BillOverUsage`); UAT and Production use ordinary paid serverless.

Promotion order is **Dev → UAT → Production**. There is no shared database and no cross-environment call path; §12.13 covers the isolation checks that were run.

### 1.6 Repository and branch model

- **Repository:** private GitHub `https://github.com/IMWeeriyasinghe/Customer-Portal-V2.git` (remote `origin`).
- **`main`** — reviewed, release-ready history. Fast-forwarded from `develop` when a version is cut.
- **`develop`** — integration branch; what Dev is deployed from. All work merges here first, via pull request.
- **`feature/<slug>` / `fix/<slug>` / `docs/<slug>`** — short-lived work branches, merged to `develop` by PR. `CONTRIBUTING.md` states: no direct pushes to `main` or `develop`.
- **`deploy/dashboard-richtext`** — an **experimental, un-merged** branch (an earlier dashboard-layout spike). Deliberately preserved, not part of any environment. Do not treat it as current behaviour.
- Tags: `dev-2026-08-30`, `uat-2026-08-30`, `prod-2026-08-30` (all → `8688fe9`); `checkpoint/derived-access-and-ux-corrections`.

### 1.7 Business capability vs application architecture vs deployment state — kept distinct

| Layer | What it means here | Where it is described |
|---|---|---|
| **Business capability** | What the portal lets each user group do (view team, view leave, administer access, preview a user, run a sync) | §1.2–§1.3, §8, `docs/USER_MANUAL.md` |
| **Application architecture** | How the frontend, API, database, integrations and scheduled job are built and interact | §3–§12 |
| **Deployment state** | Which commit/schema/flags are live in which Azure environment right now | §1.4, §13, and (authoritative, living) `docs/ENVIRONMENT_RELEASES.md` |

---

## 2. System context

### 2.1 Actors and external dependencies (verified)

| Actor / system | Type | Interaction | Trust boundary |
|---|---|---|---|
| Standard portal user | Human | Browser → frontend (HTTPS) → API (HTTPS, bearer token) | Untrusted until Entra-authenticated; then scoped by relationships |
| Client Manager | Human | As above | As above |
| Business Partner | Human | As above | As above; access is derived, never self-asserted |
| Diji CS user | Human | As above | As above |
| Portal Administrator | Human | As above, plus the `/admin` area and View-As | `is_portal_admin` checked server-side on every admin route |
| **Microsoft Entra ID** | External IdP | Frontend uses MSAL (authorization-code + PKCE, SPA) to obtain an access token; API validates the JWT against the tenant JWKS | Trusted issuer/audience allow-list only; keys fetched over HTTPS, cached 1 h |
| **BambooHR** | External SaaS (HR system of record) | API (server-side only) calls BambooHR REST endpoints with an API key; read-only. One company account (`dijitalteam`) for all environments | API key stored in Key Vault; never sent to the browser; errors sanitised before logging |
| **Azure SQL Database** | Managed data store (per environment) | API connects via `mssql+pyodbc` using a dedicated least-privilege SQL-auth login; migrations applied out-of-band | Connection string in Key Vault; reached over VNet integration, not the public firewall path |
| **Azure Blob Storage** | Object store (per environment) | API stores/serves announcement media & attachments when `CONTENT_STORAGE_BACKEND=azure`; authenticated via the API app's managed identity | `DefaultAzureCredential`; no account key or connection string |
| **Azure Key Vault** | Secret store (per environment) | App Service settings reference secrets via `@Microsoft.KeyVault(...)`; resolved by the API app's system-assigned managed identity | RBAC: "Key Vault Secrets User" for the API MI |
| **Azure App Service** | Compute (2 web apps per environment: frontend + API) | Hosts the Next.js standalone bundle (frontend) and the gunicorn/uvicorn app (API) | System-assigned managed identity per API app; HTTPS-only; custom domain + SNI cert |
| **Cloudflare DNS** | DNS (`dijitalteam.com` zone) | `CNAME` per environment → the frontend App Service default host; `asuid.<host>` `TXT` for Azure domain-ownership validation. **DNS-only, not proxied.** | Records added by the Cloudflare admin; Azure validated ownership before binding |
| **GitHub + GitHub Actions** | Source control + CI | PR-based flow; CI runs backend (`pytest`/`ruff`/alembic single-head) and frontend (`vitest`/`tsc`/`eslint`/`next build`) checks. **No Azure credentials in CI; no deployment from CI.** | CI has no secrets and no environment access |
| Public holiday ICS feed | External HTTP (unauthenticated) | API fetches `https://www.officeholidays.com/ics/sri-lanka` server-side, caches it | Plain GET, no secret; URL is a setting so it can be swapped/disabled |

### 2.2 D1 — System-context diagram

```mermaid
flowchart TB
    subgraph users["Portal users (browser)"]
      U1["Standard user / Client Manager /<br/>Business Partner / Diji CS"]
      U2["Portal Administrator"]
    end
    subgraph edge["Public edge"]
      DNS["Cloudflare DNS<br/>customerportal[-dev|-uat].dijitalteam.com<br/>DNS-only, not proxied"]
    end
    subgraph azure["Azure subscription (per environment: Dev / UAT / Prod)"]
      direction TB
      FE["App Service: Frontend<br/>Next.js standalone"]
      API["App Service: API<br/>FastAPI + gunicorn/uvicorn<br/>+ in-process scheduler"]
      SQL[("Azure SQL Database<br/>serverless")]
      BLOB[("Azure Blob Storage<br/>announcement media")]
      KV["Azure Key Vault<br/>DATABASE_URL, BAMBOO_API_KEY"]
      AI["Application Insights"]
    end
    ENTRA["Microsoft Entra ID<br/>(tenant GUID in infra params)"]
    BAMBOO["BambooHR<br/>company: dijitalteam"]
    ICS["officeholidays.com<br/>public holiday ICS"]
    GH["GitHub + GitHub Actions<br/>CI only, no deploy"]
    U1 --> DNS
    U2 --> DNS
    DNS --> FE
    FE -->|"HTTPS + Bearer JWT"| API
    U1 -.->|"MSAL sign-in (PKCE)"| ENTRA
    U2 -.->|"MSAL sign-in (PKCE)"| ENTRA
    FE -.->|"acquire token"| ENTRA
    API -->|"validate JWT vs JWKS"| ENTRA
    API -->|"mssql+pyodbc via VNet"| SQL
    API -->|"managed identity"| BLOB
    API -->|"Key Vault ref via managed identity"| KV
    API -->|"REST, API key, server-side only"| BAMBOO
    API -->|"GET ICS"| ICS
    API --> AI
    GH -.->|"deploy is manual, out of band"| API
    GH -.-> FE
    classDef ext fill:#fbe7d8,stroke:#c8791f;
    class ENTRA,BAMBOO,ICS,GH,DNS ext;
```

**Trust boundaries.** (1) The browser is untrusted; the frontend performs no security enforcement — it only hides UI. (2) The API is the sole authorization boundary: every protected route validates an Entra JWT and then computes scope server-side. (3) BambooHR credentials and the database connection string never leave the API process / Key Vault. (4) CI has no path to any environment.

---

## 3. Application architecture

### 3.1 High-level structure

Customer Portal V2 is a two-tier web application plus a synchronisation job that runs inside the API process:

- **`apps/web`** — a **Next.js 16 (App Router, TypeScript, Turbopack)** single-page-style frontend, built to a **standalone** bundle (`output: "standalone"` in `apps/web/next.config.ts`) and served by `node server.js` on Azure App Service. It renders UI, drives Microsoft sign-in via **MSAL** (`@azure/msal-browser` ^5), and calls the API with a bearer token. It performs **no authorization** — it only shows/hides UI based on `/api/v1/me`.
- **`apps/api`** — a **FastAPI + SQLAlchemy 2.x** backend on **Python 3.13**, served by **gunicorn** with **2 `uvicorn.workers.UvicornWorker` workers** (`apps/api/startup.sh`). It is the authorization boundary and the only component that touches the database, Key Vault, Blob Storage, or BambooHR.
- **Database + migration layer** — Azure SQL (Dev/UAT/Prod) / SQLite (local & CI). Schema is owned by **Alembic** (`database/migrations`), applied **out-of-band**, never on app startup.
- **Integration services** — `apps/api/app/integrations/bamboo/*` (read-only BambooHR client + normalisation) and `apps/api/app/services/sync/*` (the sync orchestrator and stages).
- **Scheduled processing** — `apps/api/app/services/scheduler.py` starts an in-process **APScheduler** `BackgroundScheduler` (one per gunicorn worker) on a fixed UTC cron (`00:00 / 06:00 / 12:00 / 18:00`). A single-row DB lock (`sync_locks`) guarantees only one run proceeds across both workers and any concurrent manual trigger.
- **Infrastructure-as-code** — `infra/main.bicep` + `infra/resources.bicep` + `infra/modules/*` describe UAT and Production. Dev was provisioned manually (no parameter file).
- **CI validation** — `.github/workflows/ci.yml` (see §15). No deployment automation exists.

### 3.2 D2 — Application / container architecture

```mermaid
flowchart TB
    subgraph browser["Browser"]
      RSC["Next.js App Router pages<br/>/ /staff /leave /calendar /admin"]
      MSAL["azure/msal-browser<br/>PKCE, sessionStorage"]
      APICLIENT["lib/api.ts typed fetch client"]
      RSC --> APICLIENT
      RSC --> MSAL
    end
    subgraph fe["App Service: Frontend (Node, node server.js)"]
      NEXT["Next.js standalone server<br/>static shell and assets only,<br/>no server-side data access"]
    end
    subgraph api["App Service: API (Python 3.13, gunicorn, 2 uvicorn workers)"]
      direction TB
      MW["Middleware: CorrelationId, CORS,<br/>no-store cache default,<br/>unhandled-exception guard"]
      ROUTERS["Routers /api/v1: me, staff, dashboard,<br/>leave, calendar, admin, data_explorer,<br/>public_config, dev"]
      DEPS["Dependencies: get_current_user (Entra JWT),<br/>get_effective_user (View-As),<br/>get_scope (compute_scope),<br/>require_portal_admin, require_no_active_view_as"]
      SVC["Services: scope, provisioning, derived_access,<br/>sync, scheduler, content_storage,<br/>calendar_holidays, audit"]
      REPO["Repositories (SQLAlchemy queries, upserts)"]
      SCHED["APScheduler BackgroundScheduler<br/>cron 00/06/12/18 UTC"]
      MW --> ROUTERS --> DEPS --> SVC --> REPO
      SCHED --> SVC
    end
    APICLIENT -->|"HTTPS, Bearer JWT, plus X-View-As-Session when impersonating"| MW
    RSC -->|"static assets"| NEXT
    REPO --> DB[("Azure SQL / SQLite")]
    SVC --> KV["Key Vault refs"]
    SVC --> BLOB[("Blob Storage")]
    SVC --> BAMBOO["BambooHR REST"]
    MSAL --> ENTRA["Entra ID"]
    DEPS --> ENTRA
```

### 3.3 D3 — Request / data-flow (authenticated data request)

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser (lib/api.ts)
    participant M as MSAL
    participant API as API (FastAPI)
    participant EN as Entra JWKS
    participant DB as Azure SQL
    participant BH as BambooHR
    Note over B: user already signed in
    B->>M: acquireTokenSilent(scope)
    M-->>B: access token JWT
    B->>API: GET /api/v1/staff with Bearer token
    API->>API: CorrelationIdMiddleware sets X-Correlation-Id
    API->>API: get_current_user then decode_and_validate_token
    API->>EN: GET discovery keys, cached 1h
    EN-->>API: JWKS
    API->>API: verify sig, exp, aud, iss, scp, then resolve email and provision user
    API->>DB: SELECT user by entra_object_id, provision if new
    API->>API: get_active_view_as_session if X-View-As-Session header present
    API->>API: get_effective_user then get_scope then compute_scope
    API->>DB: SELECT relationships, derived grants, visible employees
    DB-->>API: rows
    API-->>B: 200 StaffListItem array with X-Total-Count and Cache-Control private no-store
    Note over API,BH: BambooHR is not called on a data read, only during a sync
```

**Key point:** BambooHR is never called to serve a user request. User reads hit only the portal's own database. BambooHR is contacted only by the sync job (§11).

### 3.4 Repository / module map (verified)

| Path | Responsibility |
|---|---|
| `apps/web/app/` | Next.js App Router route entries — one `page.tsx` per route (`/`, `/staff`, `/leave`, `/calendar`, `/admin`) + `layout.tsx`, `not-found.tsx`, `globals.css`. Every page wraps its view in `<AuthGate>`. |
| `apps/web/components/` | React views: `DashboardView`, `StaffTable`, `LeaveView`, `CalendarView`, `AdminView`, plus `AuthGate`, `AuthProvider`, `SignInScreen`, `DevIdentitySelector`, `DevModeBanner`, `Footer`. |
| `apps/web/components/shell/` | App chrome: `AppShell`, `TopHeader`, `Sidebar`, `MobileDrawer`, `UserMenu`, `ViewAsBanner`, `navItems.ts`. |
| `apps/web/components/ui/` | Reusable primitives: `AuthenticatedImage`, `Avatar`/`EmployeeAvatar`, `Badge`, `Combobox`, `EmptyState`, `Pagination`, `RichText`/`RichTextEditor`, `Skeleton`. |
| `apps/web/lib/` | Cross-cutting client logic: `api.ts` (typed fetch client + every endpoint wrapper), `msal.ts` (MSAL singleton, token acquisition), `config.ts` (build-time `NEXT_PUBLIC_*`), `AuthContext.tsx`/`useAuth.ts` (auth state machine), `MeContext.tsx` (`/me` cache), `viewAsStorage.ts`, `useAccessToken`, `useAuthenticatedImage`, `useIsMobile`, `usePrefersReducedMotion`, `richText.ts`, `validateApiOrigin.ts`, `leaveDashboardMath.ts`. |
| `apps/api/app/main.py` | FastAPI app construction: logging, lifespan (start/stop scheduler), middleware stack, exception handlers, router registration, `/health/live` and `/health/ready`. |
| `apps/api/app/core/` | `config.py` (typed `Settings`, fail-closed validation), `db.py` (engine, `SessionLocal`, `get_db`, `Base`), `security.py` (Entra JWT validation), `dev_auth.py` (dev-only identity bypass), `middleware.py` (`CorrelationIdMiddleware`). |
| `apps/api/app/api/deps.py` | FastAPI dependencies: `get_current_user`, `get_active_view_as_session`, `get_effective_user`, `get_scope`, `require_portal_admin`, `require_no_active_view_as`, plus the throttled login-time derived-access reconcile helpers. |
| `apps/api/app/api/v1/` | Routers: `me`, `staff`, `dashboard`, `leave`, `calendar`, `admin`, `data_explorer`, `public_config`, `dev`. |
| `apps/api/app/models/` | 18 SQLAlchemy models (§6). `models/base.py` supplies `UUIDPKMixin` + `TimestampMixin`. |
| `apps/api/app/schemas/` | Pydantic request/response models per feature area (`me`, `staff`, `dashboard`, `leave`, `calendar`, `admin`, `data_explorer`). |
| `apps/api/app/repositories/` | Query/upsert helpers per aggregate (`employees`, `clients`, `client_managers`, `assignments`, `leave`, `leave_reads`, `announcements`/`announcements_admin`, `preassignments`, `derived_access`, `manager_employee_assignments`, `employee_client_assignments`). |
| `apps/api/app/services/` | Business logic (`scope`, `provisioning`, `derived_access`, `scheduler`, `sync/*`, `audit`, `content_storage`, `calendar_holidays`, `client_classification`, `employee_status`, `employment_lifecycle`, `display_name`, `html_sanitize`, `image_sniff`, `document_sniff`, `view_as_security`, `employee_cleanup`). |
| `apps/api/app/integrations/bamboo/` | `client.py` (read-only REST client + error sanitiser), `source.py` (fetch + normalise into `SyncInput`), `normalize.py`, `client_manager_parsing.py`, `upsert_rules.py`. |
| `apps/api/scripts/` | Operational CLIs: `promote_portal_admin.py` (bootstrap first admin), `live_bamboo_sync.py` (**local SQLite only** — cannot target Azure SQL), `cleanup_inactive_employees.py`, `reconcile_dijital_team_classification.py`, `smoke_test.py`. |
| `database/migrations/` | Alembic `env.py`, `script.py.mako`, `versions/*` (20 migrations). |
| `infra/` | `main.bicep`, `resources.bicep`, `modules/*.bicep`, `main.uat.bicepparam`, `main.prod.bicepparam`, `POST_DEPLOY_RBAC*.md`. |
| `.github/workflows/ci.yml` | CI pipeline (no deployment). |
| `docs/` | ~27 living design / decision / handover documents. |

### 3.5 Frontend to backend interaction pattern

- **One typed client.** Every call goes through `apps/web/lib/api.ts` (`apiFetch<T>` / `apiUpload<T>`). Each wrapper takes an `AuthHeaders` object (`{ Authorization, "X-View-As-Session"? }`) from the auth context; there is no ambient/global fetch.
- **Bearer token per call.** `lib/msal.ts::acquireApiToken()` returns a classified result (`ok` / `unauthenticated` / `interaction-in-progress` / `interactive-redirect-started` / `timed-out` / `error`). Callers must not collapse every non-`ok` into "session expired".
- **View-As header.** When a Portal Admin has an active View-As session, the one-time session key is sent as `X-View-As-Session`; the API's `get_effective_user` / `get_scope` substitute the target's scope for requests presenting the matching key. Starting View-As in one tab never affects the admin's other tabs.
- **Base URL is build-time.** `NEXT_PUBLIC_API_BASE_URL` and the three `NEXT_PUBLIC_ENTRA_*` values are inlined at `next build`; a per-environment web build is unavoidable (§13, §15). `next.config.ts` fails the build if the API origin is loopback / non-HTTPS (unless `ALLOW_LOCAL_API_ORIGIN=true`, never set on a deployed environment).

### 3.6 Error-handling and response conventions (verified)

| Concern | Convention |
|---|---|
| Correlation ID | `CorrelationIdMiddleware` sets `X-Correlation-Id` on every response (echoing an inbound value or generating a UUID); stored on `request.state.correlation_id`; included in logs. |
| Unhandled exception | A custom `@app.middleware("http")` catches any exception **inside** the CORS middleware, logs it with the correlation id, returns `500 {"detail": "Internal server error"}` — so a real bug surfaces as a 500 with CORS headers, not a browser "blocked by CORS" message. |
| Validation error | `RequestValidationError` handler → `422 {"detail": "Request validation failed", "errors": [...]}` (JSON-safe). |
| Auth failure | `401` with `{"error_code": "<stable code>", "message": "<text>"}`. Codes: `missing_bearer_token`, `not_configured`, `malformed_token`, `no_matching_key`, `expired_token`, `invalid_token`, `invalid_audience`, `invalid_issuer`, `missing_object_id`, `missing_scope`, `missing_email_claim`, `unknown_dev_user`, `account_deactivated`. |
| Authorization failure | `403` with a plain `detail` string (`"Portal Admin role required"`, `"This action is disabled while View-As is active. Exit View-As to make changes."`). |
| Not-found vs out-of-scope | Both return `404 "Employee not found"` — existence is never revealed to an out-of-scope caller. |
| Caching | Default `Cache-Control: private, no-store` unless the handler set its own. Only `GET /api/v1/calendar/holidays` opts into `public, max-age=3600`. Photo/media/attachment endpoints use `private, max-age=...`. |
| BambooHR errors | Sanitised (`sanitize_bamboo_error`) to scrub the API key before reaching a `SyncRun` row, the audit log, or an HTTP response. Upstream BambooHR failure on an admin trigger → `502`. |
| Sync already running | `409 "A BambooHR sync is already running. Try again shortly."` |

---

## 4. Frontend architecture and screen map

### 4.1 Routing structure (verified — `apps/web/app/`)

Next.js App Router. There is **no `middleware.ts`** — the frontend does not gate routes at the edge; each page component wraps its content in `<AuthGate>` and the API is the real boundary.

| Route | Entry file | View component | Notes |
|---|---|---|---|
| `/` | `app/page.tsx` | `DashboardView` | Landing page after sign-in |
| `/staff` | `app/staff/page.tsx` | `StaffTable` | "Assigned Team" in the nav; page heading "Assigned Staff" |
| `/leave` | `app/leave/page.tsx` | `LeaveView` | Wrapped in a decorative `.leave-page-shell` with reduced-motion-aware background |
| `/calendar` | `app/calendar/page.tsx` | `CalendarView` | Public-holiday calendar |
| `/admin` | `app/admin/page.tsx` | `AdminView` | Rendered for any authenticated user; **the API rejects non-admins** — the page itself is not a security boundary |
| `*` (not found) | `app/not-found.tsx` | — | "Page not found" + link home |

`app/layout.tsx` composes the whole shell: `<AuthProvider>` → `<DevModeBanner/>` + `<AppShell>{children}</AppShell>` + `<Footer/>`. Fonts: Geist / Geist Mono / Quicksand (the last only for the "Customer Portal" wordmark).

### 4.2 Layouts and navigation

- **`AppShell`** renders `TopHeader` (brand lockup linking to `/` with `aria-label="Dijital Team Customer Portal - go to Dashboard"`, plus `UserMenu`), `Sidebar` (desktop) / `MobileDrawer` (small screens), the `ViewAsBanner` when a View-As session is active, and the routed page.
- **`navItems.ts`** is the single nav definition: `NAV_ITEMS = [Dashboard "/", "Assigned Team" "/staff", "Leave" "/leave", "Calendar" "/calendar", "Admin" "/admin" (adminOnly)]`. `isNavItemActive(pathname, href)` handles the active state (`/` is exact-match; others match prefix).
- The **Admin** item is shown only when `me.is_portal_admin` is true; other items are always shown to an authenticated user.
- `UserMenu` shows the signed-in name and a **role label** derived from `me` (folds `is_business_partner` → "Business Partner" and combines with `client_relationships` types with a fixed precedence), plus **Sign out**.

### 4.3 Authentication / session handling (verified — `lib/AuthContext.tsx`, `lib/msal.ts`, `components/AuthGate.tsx`)

- **`AuthProvider`/`AuthContext`** exposes an auth state machine with a `mode`:
  - `loading` → still resolving.
  - `msal` → authenticated via real Entra sign-in.
  - `dev` → authenticated via the dev identity selector (dev environments only — the backend must report `dev_auth_enabled: true`).
  - `redirecting` → MSAL redirect in progress.
  - `auth-retry` → a redirect attempt failed; a "Retry" button is shown.
  - `not-configured` → no Entra registration and not a dev environment.
  - `unauthenticated` → show the sign-in screen (`SignInScreen` with a `SignInButton` and/or `DevIdentitySelector` depending on what is available).
- **`AuthGate`** renders `children` only for `mode ∈ {msal, dev}`; otherwise it renders the appropriate loading / retry / not-configured / sign-in screen.
- **MSAL config** (`lib/msal.ts`): `clientId = NEXT_PUBLIC_ENTRA_CLIENT_ID`, `authority = https://login.microsoftonline.com/<NEXT_PUBLIC_ENTRA_TENANT_ID>`, `redirectUri = window.location.origin` (a bare origin — no path), `cache.cacheLocation = "sessionStorage"`. Login scope = `[NEXT_PUBLIC_ENTRA_API_SCOPE]`. The `PublicClientApplication` is a module-level singleton constructed only client-side and only when `isEntraConfigured()` (all three `NEXT_PUBLIC_ENTRA_*` present).
- **`ensureMsalReady()`** runs `initialize()` + `handleRedirectPromise()` exactly once per page lifetime (promise cached at module scope) to avoid MSAL "interaction_in_progress" races under React strict-mode double-invocation.
- **`acquireApiToken()`** — `acquireTokenSilent`, and on `InteractionRequiredAuthError` a single guarded `acquireTokenRedirect`; every failure mode is classified rather than collapsed (see §3.5).
- **Sign-out** — `signOutRedirect()` calls `msalInstance.logoutRedirect({ account })` with no explicit `postLogoutRedirectUri`, so MSAL reuses the SPA redirect URI list.
- **Dev bypass** — when `GET /api/v1/config` reports `dev_auth_enabled: true`, `DevIdentitySelector` fetches `GET /api/v1/dev/identities` and the chosen email is sent as the `X-Dev-User-Email` header instead of a bearer token. This is gated **server-side** by `settings.environment == "dev"` (literal) — see §12.4. On deployed Dev the `ENVIRONMENT` value is `azure-dev` (not `dev`), so this bypass is inert there too.

### 4.4 API client behaviour

`lib/api.ts` exposes ~50 named wrappers over `apiFetch<T>` / `apiUpload<T>`. `apiFetch`:
- prepends `config.apiBaseUrl`, sets `method` (default `GET`), merges `AuthHeaders`, JSON-encodes a `body` when present;
- throws a typed `ApiError` (with `status` and decoded `detail`) for any non-2xx;
- `apiUpload` posts `multipart/form-data` for the two announcement upload endpoints.

The full mapping to backend routes is the **API inventory** in §5.6; every frontend wrapper corresponds 1:1 to a backend route there.

### 4.5 Responsive behaviour, accessibility, error/loading states

- **Responsive** — `Sidebar` (desktop) vs `MobileDrawer` (via `useIsMobile`); the Dashboard News grid has breakpoints at ~1100 / 720 / 460 px (stacks to a single column, then fewer tiles per row). Wide tables scroll inside their own container, not the page.
- **Accessibility** — keyboard-navigable throughout; the News carousel additionally handles ArrowLeft/ArrowRight while focused and exposes an always-visible pause/play control; `usePrefersReducedMotion` disables carousel auto-advance and the `/leave` background animation when the OS "reduce motion" setting is on; the carousel also auto-pauses on `document.hidden` (tab switch).
- **Loading** — `AuthGate` shows a "Loading…" panel; views use `Skeleton` placeholders and `EmptyState` for "no rows".
- **Error** — an `ApiError` surfaces as an inline banner in the relevant view; `AuthGate` renders a dedicated "Sign-in didn't complete / Retry" panel for `auth-retry`.

### 4.6 State-management approach

No Redux/Zustand. State is React context + hooks:
- `AuthContext` — auth mode, tokens/headers, dev identity.
- `MeContext` — a cached `/api/v1/me` result (role, scope counts, `viewing_as`), refreshed on sign-in and after View-As start/exit.
- Local component state for lists/filters/pagination.
- `sessionStorage` (MSAL cache) + a small amount of `localStorage` for UI preferences (`sidebarPreference`, `viewAsStorage`).

### 4.7 Environment-dependent configuration

Only four values, all build-time `NEXT_PUBLIC_*` (see §14): `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_ENTRA_TENANT_ID`, `NEXT_PUBLIC_ENTRA_CLIENT_ID`, `NEXT_PUBLIC_ENTRA_API_SCOPE`. There is **no runtime frontend config fetch** except the unauthenticated `GET /api/v1/config` (environment name + `dev_auth_enabled` + the three `derived_access_*` booleans).

### 4.8 Route inventory (frontend)

| Route | Page | Permitted users | APIs used (see §5.6) | Main components | Notes |
|---|---|---|---|---|---|
| `/` | Dashboard | Any authenticated user | `GET /me`, `GET /dashboard`, `GET /dashboard/media/{f}`, `GET /dashboard/announcements/{id}/attachment` | `DashboardView`, News carousel, metric cards, `RichText`, `AuthenticatedImage` | Announcements are portal-wide, not scoped |
| `/staff` | Assigned Team | Any authenticated user (list is empty if scope is empty) | `GET /me`, `GET /staff`, `GET /staff/{id}`, `GET /staff/{id}/photo`, `GET /staff/{id}/leave-balances`, `GET /staff/{id}/leave-requests` | `StaffTable`, detail panel, `EmployeeAvatar`, `Combobox` (client filter), `Pagination` | One row per visible employee-client assignment; `X-Total-Count` header |
| `/leave` | Leave | Any authenticated user | `GET /me`, `GET /leave/team-balances`, `GET /leave/recent-requests?days=` | `LeaveView`, balances table, requests table, `leaveDashboardMath` | Read-only; default 90-day window, "load full history" = `days=0` |
| `/calendar` | Calendar | Any authenticated user | `GET /me`, `GET /calendar/holidays?year=` | `CalendarView` | Identical for every user; cacheable |
| `/admin` | Admin | Portal Admin (enforced by API; page renders for all) | `GET /me` + the full `/admin/*` set (users, clients, employees, relationships, preassignments, derived-access, announcements CRUD, audit, data-explorer, sync-runs, view-as) | `AdminView` (tabbed), `Combobox`, `RichTextEditor` | Non-admin gets `403` from every `/admin/*` call |

### 4.9 D4 — Frontend navigation / screen map

```mermaid
flowchart LR
    START(["Open portal URL"]) --> AG{"AuthGate mode"}
    AG -->|"unauthenticated"| SIGNIN["SignInScreen:<br/>Sign in with Microsoft"]
    AG -->|"not-configured"| NC["Sign-in not configured"]
    AG -->|"auth-retry"| RETRY["Sign-in did not complete, Retry"]
    SIGNIN -->|"MSAL redirect"| ENTRA[["Microsoft Entra"]]
    ENTRA -->|"redirect back"| AG
    AG -->|"msal or dev"| SHELL["AppShell:<br/>TopHeader + Sidebar/Drawer + ViewAsBanner"]
    SHELL --> DASH["/ Dashboard<br/>metric cards + News carousel"]
    SHELL --> STAFF["/staff Assigned Team<br/>list then employee detail panel"]
    SHELL --> LEAVE["/leave Leave<br/>team balances + recent requests"]
    SHELL --> CAL["/calendar Calendar<br/>public holidays"]
    SHELL -. "admin only" .-> ADMIN["/admin Admin<br/>tabs: Users, Relationships, Pre-assignments,<br/>Derived Access, Dashboard Content, Audit,<br/>Data Explorer, Data Synchronization, Impersonation"]
    ADMIN --> VIEWAS["Start View-As,<br/>redirect to / as target scope"]
    VIEWAS -->|"Exit on banner"| ADMIN
    SHELL --> LOGO["Brand/logo click, back to /"]
```

### 4.10 Screen-level illustrations

This document is written to be complete **without** screenshots — every screen is specified in §4.8 (wireframe-level descriptions) and the navigation map D4. No screenshot is embedded here, and no mock-up is presented as live-system evidence (evidence rules, §0 Conventions).

Two **verified** screenshots of the **unauthenticated sign-in page** (desktop 1440×900 and mobile 390×844) were captured from the live UAT custom domain on 2026-09-01 for the companion User Manual and live on the `docs/user-manual` branch as `docs/assets/user-manual/01-sign-in.png` and `13-mobile-sign-in.png` (see `docs/USER_MANUAL.md`). They are **not on this branch** and are not reproduced here. Every other screen requires an authenticated session; those captures are outstanding (see §16 / the screenshot register below).

| Screen | Illustration status |
|---|---|
| Sign-in (desktop) | Verified screenshot captured 2026-09-01 (UAT); held on the `docs/user-manual` branch, not embedded here |
| Sign-in (mobile) | Verified screenshot captured 2026-09-01 (UAT); held on the `docs/user-manual` branch, not embedded here |
| Dashboard | Screenshot pending authenticated operator capture — structure per §4.8 / §8.11 |
| News & Updates carousel | Screenshot pending authenticated operator capture — behaviour per §8.11 |
| Assigned Team (list) | Screenshot pending authenticated operator capture — per §4.8 / §5.6 `GET /staff` |
| Employee details | Screenshot pending authenticated operator capture — fields per §5.6 `GET /staff/{id}` |
| Leave | Screenshot pending authenticated operator capture — per §4.8 / §8.7 |
| Calendar | Screenshot pending authenticated operator capture — per §8.8 |
| Admin overview | Screenshot pending authenticated operator capture — tabs per §4.8 / §10 |
| View-As candidate selection | Screenshot pending authenticated operator capture — per §10.4 |
| Active View-As state | Screenshot pending authenticated operator capture — banner per §10.6 |
| BambooHR synchronization history | Screenshot pending authenticated operator capture — per §11.10 |

---

## 5. Backend architecture and API reference

### 5.1 Application startup (`apps/api/app/main.py`)

1. `logging.basicConfig(level=INFO, ...)` — before anything else, so `logger.info` from the scheduler etc. actually reaches Azure's log stream (the app previously inherited the root `WARNING` level).
2. `settings = get_settings()` — a `@lru_cache`d `Settings` (Pydantic-settings, reads env + `.env`). `Settings.validate_for_environment()` **fails startup** if `environment ∈ {uat, prod, azure-dev}` and any of `ENTRA_TENANT_ID` / `ENTRA_API_AUDIENCE` / `ENTRA_ALLOWED_ISSUERS` is missing, or `DATABASE_URL` is SQLite. Also fails if `CONTENT_STORAGE_BACKEND=azure` without the two storage settings.
3. `FastAPI(title="Diji Customer Portal API", version="0.1.0", lifespan=lifespan)`. The lifespan **starts the APScheduler** on entry (`start_scheduler(settings)`) and shuts it down on exit.
4. Middleware (registration order matters — see §5.2).
5. Routers registered under `prefix="/api/v1"`.
6. `/health/live` and `/health/ready` defined directly on the app (no `/api/v1` prefix).

### 5.2 Middleware stack (outermost → innermost)

| Order | Middleware | Effect |
|---|---|---|
| 1 (outer) | `CORSMiddleware` | `allow_origins = settings.allowed_origins_list` (exact-match, comma-separated `ALLOWED_ORIGINS`), `allow_credentials=True`, `allow_methods=["*"]`, `allow_headers=["*"]`. **No wildcard origin** (incompatible with `allow_credentials`). |
| 2 | `CorrelationIdMiddleware` | Sets/echoes `X-Correlation-Id`. |
| 3 | `default_no_store_cache_control` (`@app.middleware`) | Adds `Cache-Control: private, no-store` unless the handler set its own. |
| 4 (inner) | `catch_unhandled_exceptions` (`@app.middleware`) | Wraps the handler; converts any exception to `500 {"detail": "Internal server error"}` **inside** CORS so the response keeps CORS headers. |

Plus a `RequestValidationError` exception handler for a consistent `422` shape.

### 5.3 Dependency injection & the auth/scope chain (`apps/api/app/api/deps.py`)

```
get_db ─────────────► SQLAlchemy Session (per request, closed after)
get_settings ───────► cached Settings

get_current_user
  ├─ dev bypass (only if settings.environment == "dev" AND X-Dev-User-Email AND no Authorization)
  │     └─ resolve_dev_user() → seeded User by normalized email (never creates one)
  └─ normal path
        ├─ extract_bearer_token(Authorization)  → 401 missing_bearer_token
        ├─ decode_and_validate_token()          → 401 <stable code>  (see §12.2)
        ├─ resolve_entra_email(claims)          → 401 missing_email_claim
        └─ get_or_provision_user(oid, email, name)  → User (provisions on first login)
  └─ then _maybe_reconcile_derived_access() (throttled; login-time BP/CM reconcile — §11.4)
  └─ 401 account_deactivated if not user.is_active

get_active_view_as_session(current_user, X-View-As-Session header)
  └─ actor's not-ended, not-expired ViewAsSession whose SHA-256 key hash matches the presented key
     (expired sessions are lazily closed + audited here)

get_effective_user(current_user, session)
  └─ session.target_user_id → that User, else current_user  (PROSPECTIVE sessions have NULL target → current_user)

get_scope(effective_user, session)
  ├─ PROSPECTIVE session → compute_prospective_scope(db, session.prospective_email_normalized); fail-closed to empty non-admin Scope
  └─ else → compute_scope(db, effective_user)

require_portal_admin(current_user)      → 403 "Portal Admin role required" unless is_portal_admin
require_no_active_view_as(session)      → 403 while a View-As session is active (guards mutating admin routes)
```

### 5.4 Service layer

Pure-ish domain modules that never own a transaction unless documented (`derived_access.py` and the sync stages explicitly do not commit — the caller does). Highlights:

- **`scope.py`** — `compute_scope(db, user) -> Scope`. The single authorization scope calculator (§9).
- **`provisioning.py`** — `get_or_provision_user`, pre-assignment conversion, identity refresh/quarantine (§8.12).
- **`derived_access.py`** — `reconcile_user` (narrow), `reconcile_all` (full), `compute_prospective_scope` (pre-login preview), `find_orphaned_derived_access` (read-only diagnostics) (§11.4).
- **`sync/orchestrator.py`** — `run_full_sync(db, SyncInput, mode, source)` — fixed stage order, dry-run rollback, one `SyncRun` row.
- **`sync/lock.py`** — `try_acquire_sync_lock` / `release_sync_lock` (atomic compare-and-set on the single `sync_locks` row; 30-min stale reclaim).
- **`sync/db_retry.py`** — `call_with_db_resume_retry` (bounded retry/backoff for the transient Azure SQL serverless auto-resume error `40613`).
- **`scheduler.py`** — `start_scheduler`, `run_scheduled_sync`, `shutdown_scheduler`.
- **`audit.py`** — `record_audit_event(...)` → an `audit_events` row (`db.add` + `db.commit` + `db.refresh`).
- **`content_storage.py`** — local-disk or Azure Blob storage for announcement media/attachments (`get_storage()` picks by `CONTENT_STORAGE_BACKEND`).
- **`calendar_holidays.py`** — fetches + parses the ICS feed, cached in-process.
- **`html_sanitize.py`** (uses `nh3`), `image_sniff.py`, `document_sniff.py` — content-safety helpers for announcement rich text / uploads.
- **`view_as_security.py`** — `generate_session_key` (`secrets.token_urlsafe(32)`), `hash_session_key` (SHA-256), `session_key_matches` (`hmac.compare_digest`).

### 5.5 Persistence layer

- `apps/api/app/core/db.py` builds the engine from `DATABASE_URL`. For `mssql+pyodbc` URLs it also attaches a connection-level transient-resume retry wrapper (`_attach_connect_resume_retry`) and pool sizing; for SQLite it is a plain engine.
- **Managed-identity SQL auth is a known unfixed defect** (see §21): the token-listener path in `db.py` collides with pyodbc auto-injecting `Trusted_Connection=Yes` when the URL has no username. Every environment therefore uses a **dedicated least-privilege SQL-auth login** (`db_datareader` + `db_datawriter`, no DDL) whose connection string is the Key Vault `database-url` secret.
- Repositories issue SQLAlchemy Core/ORM queries and `source_key` / natural-key **upserts** (so a re-run yields "updated", never "created" — idempotency by construction).
- `get_db` yields a `Session` and closes it after the request; most write routes `db.commit()` explicitly.

### 5.6 API inventory (verified from routers)

All routes are under `/api/v1` unless noted. "Auth" = Entra bearer token required (or the dev bypass). "Admin" = also `require_portal_admin`. "No-VA" = also `require_no_active_view_as` (blocked while impersonating).

#### Health & config (no auth)

| Method | Route | Purpose | Auth | Response |
|---|---|---|---|---|
| GET | `/health/live` | Liveness — process can respond | none | `{"status":"ok"}` |
| GET | `/health/ready` | Readiness — `SELECT 1` against DB | none | `{"status","checks":{"database":"ok"|"unavailable"}}` (503 if not ok); never leaks a connection string |
| GET | `/api/v1/config` | Non-sensitive runtime flags | none | `PublicConfigOut{ environment, dev_auth_enabled, derived_access_read_enabled, derived_access_login_reconcile_enabled, derived_access_sync_reconcile_enabled }` |
| GET | `/api/v1/dev/identities` | Seeded dev identities for the selector | none, **dev-only** | `list[DevIdentityOut]`; **404 unless `settings.environment == "dev"`** |

#### Me

| Method | Route | Purpose | Auth | Response / notes |
|---|---|---|---|---|
| GET | `/api/v1/me` | Caller's identity + computed scope summary | Auth | `MeOut` — `user_id` (nullable; null for a prospective View-As), `email`, `display_name`, `is_portal_admin`, `client_relationships[]` (`client_id`, `assignment_type`, `manager_scope`, `source`), `visible_client_count`, `visible_employee_count`, `represented_client_count`, `client_scope_kind` (`all` / `client` / `assigned` / `employee`), `is_business_partner`, `viewing_as` (nullable `ViewingAsOut`: actor + target emails/names, `expires_at`, `is_prospective`) |

#### Staff (Assigned Team)

| Method | Route | Purpose | Auth | Notes |
|---|---|---|---|---|
| GET | `/api/v1/staff` | Visible employees — one row per visible employee-client assignment | Auth (scope) | Query: `client_id?` (narrow only), `q?` (name/title/email/employee-number search), `limit?` (1–500), `offset?`. `X-Total-Count` header = total visible **rows** (a multi-client employee counts more than once). |
| GET | `/api/v1/staff/{employee_id}` | Employee detail | Auth (scope) | Query `client_id?` restricts to that one relationship. Returns `StaffDetail` (job title, status, client relationship(s), managers for the selected client, `manager_name/email/employee_number` "Reports To", `manager_bamboo_id`, `bamboo_employee_id`, `employee_number`, `employment_lifecycle_state`, work pattern, public-holiday calendar, DOB, hire date, `has_photo`). **404 for both nonexistent and out-of-scope.** |
| GET | `/api/v1/staff/{employee_id}/photo` | Photo, proxied from BambooHR's `photo_url` | Auth (scope) | Same 404 rule. Content-type sniffed/allow-listed. `Cache-Control: private, max-age=86400`. |
| GET | `/api/v1/staff/{employee_id}/leave-balances` | That employee's leave balances | Auth (scope) | `list[LeaveBalanceOut]` |
| GET | `/api/v1/staff/{employee_id}/leave-requests` | That employee's leave requests | Auth (scope) | `list[LeaveRequestOut]` |

#### Dashboard

| Method | Route | Purpose | Auth | Notes |
|---|---|---|---|---|
| GET | `/api/v1/dashboard` | Hero + News announcements | Auth (**not** scoped — portal-wide) | `DashboardOut{ hero[], news[] }` of `AnnouncementOut` |
| GET | `/api/v1/dashboard/media/{filename}` | Announcement image bytes | Auth | Path-traversal-safe; `private, max-age=86400`, `X-Content-Type-Options: nosniff` |
| GET | `/api/v1/dashboard/announcements/{id}/attachment` | Announcement PDF download | Auth | `Content-Disposition` uses the stored original name; `private, max-age=3600` |

#### Leave

| Method | Route | Purpose | Auth | Notes |
|---|---|---|---|---|
| GET | `/api/v1/leave/team-balances` | Current leave balances for every visible employee, one bulk query | Auth (scope) | `list[TeamBalanceRow]` (per employee, list of `TeamLeaveTypeBalance`) |
| GET | `/api/v1/leave/recent-requests` | Visible leave requests | Auth (scope) | Query `days` (default **90**, `0` = full history). `duration_days` is an inclusive day count. Sorting/filtering/paging is client-side. |

#### Calendar

| Method | Route | Purpose | Auth | Notes |
|---|---|---|---|---|
| GET | `/api/v1/calendar/holidays` | Public-holiday calendar | Auth | Query `year` (default current). Identical for every caller → `Cache-Control: public, max-age=3600`. Returns `CalendarHolidaysOut{ year, configured, holidays[], error?, fetched_at? }`. Feed URL = `PUBLIC_HOLIDAY_ICS_URL`. |

#### Admin — View-As (impersonation)

| Method | Route | Purpose | Auth | Notes |
|---|---|---|---|---|
| POST | `/api/v1/admin/view-as` | Start a session | Admin | Body `StartViewAsRequest{ target_user_id? \| target_email?, reason }` — **exactly one** of the targets (400 otherwise). `target_email` that resolves to a real user → PROVISIONED; otherwise → PROSPECTIVE (pre-login preview) via `compute_prospective_scope` (400 with a reason if ineligible). One active session per admin (409 otherwise). 400 "Cannot view-as yourself". Returns `ViewAsSessionOut` **including the one-time `session_key`** (only here — never stored/logged). TTL = **30 minutes**. Audited `view_as.start`. |
| DELETE | `/api/v1/admin/view-as/{session_id}` | End a session | Admin | `204`. Audited `view_as.end` (`ended_reason="admin"`). |
| GET | `/api/v1/admin/view-as/active` | The admin's current session (if any) | Admin | `ViewAsSessionOut \| null` |
| GET | `/api/v1/admin/view-as/candidates` | Searchable candidate list | Admin | Query `q?`. Union of provisioned users + BP-eligible `employees.manager_email` + active `client_managers` emails + PENDING/APPROVED `portal_preassignments` for `CLIENT_USER`/`CLIENT_MANAGER`/`DIJI_CS` (a `PORTAL_ADMIN` preassignment is excluded entirely). Per candidate: email, display name, roles, `has_logged_in`, represented employee/client counts, `eligible`, `ineligible_reason`. |

#### Admin — users & relationships

| Method | Route | Purpose | Auth |
|---|---|---|---|
| GET | `/api/v1/admin/users` (`?q=`) | List portal users | Admin |
| GET | `/api/v1/admin/users/{user_id}` | User detail (incl. derived grants & suppressions) | Admin |
| PATCH | `/api/v1/admin/users/{user_id}/active` | Activate/deactivate (cannot deactivate self) | Admin, No-VA |
| GET | `/api/v1/admin/clients` | List clients | Admin |
| GET | `/api/v1/admin/employees` | List employees | Admin |
| GET | `/api/v1/admin/relationships` | List all `user_client_assignments` | Admin |
| POST | `/api/v1/admin/user-client-assignments` | Grant a Client User/Manager/Diji CS relationship (idempotent — returns the existing ACTIVE row) | Admin, No-VA |
| PATCH | `/api/v1/admin/user-client-assignments/{id}` | Revoke (`status=REVOKED` only) | Admin, No-VA |
| POST | `/api/v1/admin/manager-employee-assignments` | Add an explicit team member to a TEAM_SCOPED manager (same-client validation → 400) | Admin, No-VA |
| PATCH | `/api/v1/admin/manager-employee-assignments/{id}` | Revoke (`status=REVOKED` only) | Admin, No-VA |

#### Admin — pre-assignments

| Method | Route | Purpose | Auth |
|---|---|---|---|
| GET | `/api/v1/admin/preassignments` | List | Admin |
| POST | `/api/v1/admin/preassignments` | Create (only `mode=ADD` accepted; `intended_role ∈ CLIENT_USER/CLIENT_MANAGER/DIJI_CS/PORTAL_ADMIN`) | Admin, No-VA |
| PATCH | `/api/v1/admin/preassignments/{id}` | Set status `APPROVED`/`REJECTED`/`PENDING` | Admin, No-VA |

#### Admin — derived access

| Method | Route | Purpose | Auth |
|---|---|---|---|
| GET | `/api/v1/admin/derived-access-grants` (`?user_id=`) | List materialised derived grants | Admin |
| POST | `/api/v1/admin/derived-access-suppressions` | Create a suppression (reason required) for a grant `source_key` | Admin, No-VA |
| PATCH | `/api/v1/admin/derived-access-suppressions/{id}` | Lift a suppression | Admin, No-VA |
| POST | `/api/v1/admin/users/{user_id}/reconcile-derived-access` (`?dry_run=`) | Reconcile one user's derived access. `dry_run=false` requires `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` (else 403). | Admin, No-VA |
| GET | `/api/v1/admin/derived-access/dry-run` (`?user_id=`) | Read-only proposed-change report (one user or full) — always available regardless of flags | Admin |
| GET | `/api/v1/admin/derived-access/orphans` | Read-only diagnostics (`find_orphaned_derived_access`) | Admin |

#### Admin — Dashboard content (announcements)

| Method | Route | Purpose | Auth |
|---|---|---|---|
| GET | `/api/v1/admin/announcements` | List all (incl. inactive) | Admin |
| POST | `/api/v1/admin/announcements` | Create (`display_area` `Hero`/`News`; title required; rich text sanitised) | Admin, No-VA |
| PATCH | `/api/v1/admin/announcements/{id}` | Update | Admin, No-VA |
| DELETE | `/api/v1/admin/announcements/{id}` | Delete (also deletes stored media/attachment) | Admin, No-VA |
| POST | `/api/v1/admin/announcements/media` | Upload an image (multipart; ≤ `ANNOUNCEMENT_MEDIA_MAX_BYTES`) | Admin, No-VA |
| DELETE | `/api/v1/admin/announcements/media?url=` | Delete a staged (not-yet-referenced) image | Admin, No-VA |
| POST | `/api/v1/admin/announcements/attachment` | Upload a PDF (multipart; ≤ `ANNOUNCEMENT_ATTACHMENT_MAX_BYTES`; PDF sniffed) | Admin, No-VA |

#### Admin — audit & data explorer

| Method | Route | Purpose | Auth |
|---|---|---|---|
| GET | `/api/v1/admin/audit-events` | Raw audit event list | Admin |
| GET | `/api/v1/admin/audit-timeline` | Humanised timeline (audit events + synthesised scheduled-sync entries, "System — BambooHR Scheduler" actor) | Admin |
| GET | `/api/v1/admin/data-explorer/tables` | Allow-listed browsable tables | Admin |
| GET | `/api/v1/admin/data-explorer/{table_key}` | One page of rows for an allow-listed table (`page`, `page_size` ≤ 200, `q`) — **404 for any key not in the allow-list**; each call writes an `audit_events` row | Admin |

Data Explorer allow-list (13 tables, curated column sets, no dynamic reflection): `employees`, `clients`, `client_managers`, `employee_client_assignments`, `employee_client_assignment_managers`, `user_client_assignments`, `manager_employee_assignments`, `leave_types`, `leave_balances`, `leave_requests`, `users`. (No password/token/secret column exists on any model, so no column-level redaction is needed — only deliberate selection.)

#### Admin — BambooHR synchronization

| Method | Route | Purpose | Auth |
|---|---|---|---|
| POST | `/api/v1/admin/sync-runs` | Trigger a manual sync. Body `{ dry_run: bool = false }`. `dry_run=false` requires `ENABLE_BAMBOO_SYNC_WRITES=true` (else 403). 400 if BambooHR unconfigured. 409 if a sync is already running. 502 on a BambooHR fetch error (sanitised). Returns `SyncRunOut{ id, correlation_id, status, mode, source, started_at, completed_at, step_results, sanitized_error }`. Audited `sync_run.trigger`. | Admin, No-VA |
| GET | `/api/v1/admin/sync-runs` | Recent sync run history (newest first) | Admin |

### 5.7 Not exposed / deliberately absent

- No public/anonymous data endpoints (only health + `/config` + dev identities).
- No `PUT`; updates are `PATCH`. No bulk mutation endpoints.
- No endpoint returns another environment's data or a raw secret.
- `scripts/live_bamboo_sync.py` is a **local-only** CLI (hardcoded to a local SQLite file) — it cannot and does not touch any Azure environment.

---

## 6. Data architecture

### 6.1 Conventions

- Every application table has a **UUID primary key** `id` (`UUIDPKMixin`, default `uuid.uuid4`) and, except `sync_locks`, `created_at` / `updated_at` `DateTime(timezone=True)` columns (`TimestampMixin`, `updated_at` has `onupdate`). These are omitted from the per-table column lists below for brevity and shown once here.
- Types listed are the SQLAlchemy column types (`String(n)`, `Unicode(n)` = NVARCHAR on SQL Server, `Numeric(10,2)`, `Date`, `DateTime(timezone=True)`, `Boolean`, `Uuid`, `JSON`).
- **"FK"** = a real SQLAlchemy `ForeignKey`. `derived_access_grants.client_id` / `.employee_id` and `derived_access_suppressions.client_id` / `.employee_id` are **plain `Uuid` columns, deliberately not FKs**, so a derived grant survives a purged employee / churned client and is closed by the next reconciliation rather than cascade-deleted.
- **Uniqueness of "the ACTIVE relationship"** for `user_client_assignments` and `client_managers` is enforced at the repository/service layer, not by a DB partial-unique index (SQLite and Azure SQL express filtered uniqueness differently). `source_key` columns *are* DB-unique.
- Personal data: `employees` and `users` (and any table joining to them) carry personal information. See the "Personal data" column below.

### 6.2 Data dictionary — application tables (18)

#### `users` — canonical portal identity

| Column | Type | Null | Key / constraint | Source | Description |
|---|---|---|---|---|---|
| id | Uuid | no | PK | portal | |
| entra_object_id | String(64) | **yes** | unique, indexed | Entra token `oid` | The trusted identity anchor after first login. Null only before first login is impossible in practice (rows are created at first login) but nullable in schema. |
| email | String(320) | no | indexed | Entra token email claim | Verified email; kept current from the token. |
| email_normalized | String(320) | no | indexed (not unique) | derived | `email.strip().lower()`. Used as a *discovery* key (BP/CM matching), never as identity. |
| display_name | String(256) | no ("" default) | | Entra `name` claim | Backfilled only when blank. |
| is_portal_admin | Boolean | no (false) | | portal | The single global role. |
| is_active | Boolean | no (true) | | portal | Deactivated users get 401 `account_deactivated`. |
| derived_access_reconciled_at | DateTime(tz) | yes | | portal | Throttle state for login-time narrow reconcile. NULL ⇒ never reconciled. |
| needs_derived_reconcile | Boolean | no (false) | | portal / full sync | One-shot "re-evaluate this identity sooner" flag. |
| derived_access_quarantined_at | DateTime(tz) | yes | | portal | Identity fail-closed quarantine. While set, `compute_scope` ignores **all** derived grants for this user (direct grants unaffected). |

Personal data: **yes** (email, name). Lifecycle: never hard-deleted; `is_active=false` to disable. Rule: `entra_object_id` is identity; a changed verified email updates `email`/`email_normalized`, audits `identity.email_updated`, and quarantines derived access until a clean reconcile.

#### `employees` — one record per BambooHR employee (active + confirmed future starters only)

| Column | Type | Null | Key / constraint | Source | Description |
|---|---|---|---|---|---|
| id | Uuid | no | PK | portal | |
| bamboo_employee_id | String(32) | no | **unique, indexed** | BambooHR `id` field | The sole identity/lookup key. |
| employee_number | String(32) | no ("") | indexed (not unique) | BambooHR `employeeNumber` | Company payroll/HR number. **Never** a BambooHR lookup key; distinct from `bamboo_employee_id`. Blank if BambooHR has none. |
| first_name / last_name | String(128) | no ("") | | BambooHR | |
| display_name | String(256) | no ("") | | BambooHR directory | |
| work_email | String(320) | no ("") | | BambooHR | |
| mobile_phone | String(64) | no ("") | | BambooHR | |
| job_title | String(256) | no ("") | | BambooHR | |
| status | String(32) | no ("Active") | | BambooHR (canonicalised) | Canonical `Active` / `Inactive` / `Terminated` / `Unknown` (see `employee_status.py`). Only `Active` (+ future starters) are persisted. |
| photo_url | String(1024) | no ("") | | BambooHR directory | Proxied by `GET /staff/{id}/photo`. |
| date_of_birth / hire_date | Date | yes | | BambooHR | |
| work_pattern | String(256) | no ("") | | BambooHR Client Details (primary assignment mirror) | Authoritative value is per-assignment (see `employee_client_assignments`). |
| public_holiday_calendar | String(256) | no ("") | | BambooHR Client Details (primary assignment mirror) | Which holiday calendar applies to this person. |
| manager_bamboo_id | String(32) | no ("") | | BambooHR Job Info `supervisorEId` | "Reports To" supervisor's BambooHR id. Never grants access on its own. |
| manager_employee_number | String(32) | no ("") | | resolved from supervisor's record | Supervisor's own Employee Number. |
| manager_name | String(256) | no ("") | | resolved | Supervisor display name. |
| manager_email | String(320) | no ("") | | resolved | **Supervisor's work email — the Business-Partner derivation key.** A user whose verified login email equals this becomes a derived Business Partner for this employee. |
| employment_lifecycle_state | String(32) | no ("ACTIVE") | | derived (`employment_lifecycle.py`) | `ACTIVE` or `FUTURE_STARTER` (only these two are persisted). A future hire date takes precedence over a BambooHR "Active" status. |

Personal data: **yes**. Lifecycle: soft-deactivated by `reconcile_missing_employees_stage` when no longer seen; **physically purged** later by `purge_confirmed_inactive_employees_stage` (confirmed Inactive/Terminated only, guarded — see §11.7).

#### `clients` — canonical client

| Column | Type | Null | Key / constraint | Source | Description |
|---|---|---|---|---|---|
| id | Uuid | no | PK | portal | |
| name | String(256) | no | | BambooHR Client Details | |
| name_normalized | String(256) | no | indexed | derived | Match/dedupe key. |
| source_key | String(128) | **yes** | unique | BambooHR/client source | Stable source id where present. |
| is_active | Boolean | no (true) | | sync (`sync_client_active_status_stage`) | |
| classification | String(32) | no ("external") | | portal (`client_classification.py`) | `external` / `dijital_team` / `internal_bench` / `needs_review`. **Authoritative** for what kind of client row this is. |
| is_internal_bench | Boolean | no (false) | | kept in lockstep with `classification` | Hard authorization boundary: `CLIENT_USER`/`CLIENT_MANAGER` (external roles) **never** see a bench/`needs_review` client; `DIJI_CS`/Portal Admin unaffected. |

Personal data: no. Lifecycle: `is_active` toggled by sync; never hard-deleted by normal flows.

#### `employee_client_assignments` — current & historical employee↔client relationship

| Column | Type | Null | Key / constraint | Source | Description |
|---|---|---|---|---|---|
| id | Uuid | no | PK | | |
| employee_id | Uuid | no | **FK → employees.id**, indexed | | |
| client_id | Uuid | no | **FK → clients.id**, indexed | | |
| source_key | String(256) | no | **unique, indexed** | BambooHR Client Details row key | Idempotent upsert key. |
| status | String(16) | no ("CURRENT") | | | `CURRENT` \| `CLOSED` — history is preserved, never hard-deleted. |
| start_date / end_date | Date | yes | | BambooHR | |
| work_pattern / public_holiday_calendar | String(256) | no ("") | | BambooHR Client Details | **Authoritative** per-engagement values (the `employees` mirror is convenience only). |

Personal data: indirect (joins to `employees`). Note: the old raw `client_manager_name/_email/_phone` text columns were **removed** — the normalised `client_managers` + junction own that now.

#### `client_managers` — normalised Client Manager identities (one per distinct client+manager)

| Column | Type | Null | Key / constraint | Source | Description |
|---|---|---|---|---|---|
| id | Uuid | no | PK | | |
| client_id | Uuid | no | **FK → clients.id**, indexed | | |
| manager_name | String(256) | no ("") | | BambooHR Client Details | |
| manager_email | String(320) | no ("") | | BambooHR | |
| manager_email_normalized | String(320) | no ("") | indexed | derived | **The Client-Manager derivation key** — a user whose verified email equals this, for a client they are already admin-approved to manage, sees that client's team. |
| manager_phone | String(64) | no ("") | | BambooHR | |
| source | String(32) | no ("BAMBOO_HR") | | | |
| source_key | String(320) | no | **unique, indexed** | derived (email-based when available, else scoped to the Client Details row) | |
| is_active | Boolean | no (true) | | `_reconcile_stale_client_managers` | |
| first_seen_at / last_seen_at / last_synced_at | DateTime(tz) | no | | sync | |

Personal data: **yes** (manager identity). Identity is by normalised email when present; a manager row with no email is never merged by name — it is scoped to its originating Client Details row.

#### `employee_client_assignment_managers` — junction: which ClientManager applies to which assignment

| Column | Type | Null | Key / constraint | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| employee_client_assignment_id | Uuid | no | **FK → employee_client_assignments.id**, indexed | |
| client_manager_id | Uuid | no | **FK → client_managers.id**, indexed | |
| source / source_key | String(32) / String(320) | no | `source_key` unique, indexed | |
| is_current | Boolean | no (true) | | Live-resolved per request by `scope.py` to compute a manager's visible employees. |
| first_seen_at / last_seen_at | DateTime(tz) | no | | |

Many-to-many at the schema level (an assignment could in principle have >1 current manager) even though today's BambooHR data produces one.

#### `user_client_assignments` — Client User / Client Manager / Diji CS relationship

| Column | Type | Null | Key / constraint | Source | Description |
|---|---|---|---|---|---|
| id | Uuid | no | PK | | |
| user_id | Uuid | no | **FK → users.id**, indexed | | |
| client_id | Uuid | no | **FK → clients.id**, indexed | | |
| assignment_type | String(32) | no | | portal | `CLIENT_USER` \| `CLIENT_MANAGER` \| `DIJI_CS` |
| manager_scope | String(16) | yes | | portal | `CLIENT_WIDE` \| `TEAM_SCOPED` — only meaningful for `CLIENT_MANAGER` |
| status | String(16) | no ("ACTIVE") | | portal | `ACTIVE` \| `REVOKED` — never hard-deleted |
| granted_by_user_id / revoked_by_user_id | Uuid | yes | **FK → users.id** | portal | Actor attribution |
| revoked_at | DateTime(tz) | yes | | portal | |
| source | String(32) | no ("PORTAL") | | portal | `PORTAL` today for every row (BambooHR sync never writes here). `BAMBOO_HR`/`SYSTEM`/`LEGACY_MIGRATION` are reserved. |
| effective_start / effective_end | Date | yes | | portal | Optional effective-dating, independent of `status`. |

Personal data: indirect. **100% portal-created** — the BambooHR sync never writes an authorization relationship.

#### `manager_employee_assignments` — explicit team members for a TEAM_SCOPED manager

| Column | Type | Null | Key / constraint | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| user_client_assignment_id | Uuid | no | **FK → user_client_assignments.id**, indexed | The manager relationship this team belongs to |
| employee_id | Uuid | no | **FK → employees.id**, indexed | |
| status | String(16) | no ("ACTIVE") | | `ACTIVE` \| `REVOKED` |
| revoked_at | DateTime(tz) | yes | | |
| source | String(32) | no ("PORTAL") | | |
| effective_start / effective_end | Date | yes | | |
| granted_by_user_id / revoked_by_user_id | Uuid | yes | **FK → users.id** | |

#### `portal_preassignments` — approved access intent before first login

| Column | Type | Null | Key / constraint | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| email / email_normalized | String(320) | no | indexed | Match key for a future login |
| intended_role | String(32) | no | | `CLIENT_USER` \| `CLIENT_MANAGER` \| `DIJI_CS` \| `PORTAL_ADMIN` |
| client_id_hint | String(64) | yes | | Plain string (not FK) — a malformed/inactive hint never silently grants broad access |
| status | String(16) | no ("PENDING") | | `PENDING` \| `APPROVED` \| `CONVERTED` \| `REJECTED` |
| mode | String(16) | no ("ADD") | | Only `ADD` is honoured; `REPLACE`/`RESTRICT` reserved, rejected by the admin API |
| converted_at / converted_user_id | DateTime(tz) / Uuid (**FK → users.id**) | yes | | Set exactly once on activation |
| source | String(32) | no ("ADMIN") | | `ADMIN` \| `DEV_SEED` |

Converted **exactly once**, for both a brand-new and an existing user. `CLIENT_MANAGER` from a pre-assignment always becomes `CLIENT_WIDE` (a derived CM grant, by contrast, is always `TEAM_SCOPED`).

#### `derived_access_grants` — materialised, provenance-bearing derived access

| Column | Type | Null | Key / constraint | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| user_id | Uuid | no | **FK → users.id**, indexed | |
| entra_object_id | String(64) | no | indexed | Binding evidence — copied from `users.entra_object_id` at derive time; a mismatch on reconcile fails closed |
| kind | String(32) | no | | `BUSINESS_PARTNER` \| `CLIENT_MANAGER` |
| client_id | Uuid | yes | **plain Uuid, no FK** | CM only |
| employee_id | Uuid | yes | **plain Uuid, no FK** | BP only |
| manager_scope | String(16) | yes | | `TEAM_SCOPED` for CM (never `CLIENT_WIDE`) |
| status | String(16) | no ("ACTIVE") | | `ACTIVE` \| `REVOKED` (soft revoke; history retained) |
| source | String(32) | no | | `BAMBOOHR_REPORTS_TO` (BP) \| `BAMBOOHR_CLIENT_DETAILS` (CM) |
| source_key | String(320) | no | **unique, indexed** | `derived:bp:<user>:<employee>` or `derived:cm:<user>:<client>` |
| first_derived_at / last_verified_at | DateTime(tz) | no | | |
| revoked_at | DateTime(tz) | yes | | |

Written **only** by reconciliation (`derived_access.py`), never by a direct admin action. Read **additively** by `compute_scope` when `DERIVED_ACCESS_READ_ENABLED` is true and the user is not quarantined.

#### `derived_access_suppressions` — durable admin exception

| Column | Type | Null | Key / constraint | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| suppression_key | String(320) | no | **unique, indexed** | Equals the grant `source_key` it blocks |
| kind | String(32) | no | | `BUSINESS_PARTNER` \| `CLIENT_MANAGER` |
| user_id | Uuid | yes | **FK → users.id**, indexed | |
| client_id / employee_id | Uuid | yes | **plain Uuid, no FK** | |
| is_active | Boolean | no (true) | | While active, reconciliation must not (re)create the grant and must revoke it if ACTIVE |
| reason | String(512) | no | | Required |
| suppressed_by_user_id | Uuid | no | **FK → users.id** | |
| suppressed_at | DateTime(tz) | no | | |
| expires_at | DateTime(tz) | yes | | Optional auto-expiry |
| lifted_by_user_id / lifted_at | Uuid (**FK → users.id**) / DateTime(tz) | yes | | |

#### `view_as_sessions` — server-side admin View-As lifecycle

| Column | Type | Null | Key / constraint | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| actor_user_id | Uuid | no | **FK → users.id**, indexed | The authenticated admin — never changes |
| target_user_id | Uuid | **yes** | **FK → users.id**, indexed | Real target for a `PROVISIONED` session; **NULL for `PROSPECTIVE`** |
| target_kind | String(16) | no ("PROVISIONED") | | `PROVISIONED` \| `PROSPECTIVE` |
| prospective_email_normalized | String(320) | yes | | The previewed not-yet-signed-in identity (PROSPECTIVE only) |
| prospective_display_name | String(256) | yes | | |
| reason | String(512) | no | | Required at start |
| started_at | DateTime(tz) | no | | |
| ended_at | DateTime(tz) | yes | | NULL ⇒ active |
| session_key_hash | String(64) | no | indexed | SHA-256 of the one-time raw key (returned to the browser once, never stored/logged) |
| expires_at | DateTime(tz) | no | | TTL 30 min; expired sessions auto-close + audit on next use |
| ended_reason | String(16) | no ("") | | `admin` \| `expired` |

Invariant (application-enforced, no DB CHECK): exactly one of `target_user_id` / `prospective_email_normalized` is set, matching `target_kind`.

#### `leave_types`

| Column | Type | Null | Key | Source |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| bamboo_type_id | String(32) | no | unique, indexed | BambooHR `/meta/time_off/types` |
| name | String(128) | no | | BambooHR |
| units | String(32) | no ("hours") | | BambooHR |

#### `leave_balance_snapshots`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| employee_id | Uuid | no | **FK → employees.id**, indexed | |
| client_id | Uuid | yes | **FK → clients.id**, indexed | |
| leave_type_id | Uuid | no | **FK → leave_types.id**, indexed | |
| as_of_date | Date | no | indexed | Time-stamped balance |
| balance | Numeric(10,2) | no | | Retains source unit |
| used_year_to_date | Numeric(10,2) | no (0) | | |
| units | String(32) | no ("hours") | | |
| retrieved_at | DateTime(tz) | no | | |

#### `leave_requests`

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| employee_id | Uuid | no | **FK → employees.id**, indexed | |
| client_id | Uuid | yes | **FK → clients.id**, indexed | |
| leave_type_id | Uuid | no | **FK → leave_types.id**, indexed | |
| bamboo_request_id | String(64) | no | **unique, indexed** | Idempotent upsert key |
| status | String(32) | no | | BambooHR request status |
| start_date / end_date | Date | no | | |
| amount | Numeric(10,2) | no | | |
| units | String(32) | no ("hours") | | |

Personal data: **yes** (an individual's leave). The portal **never writes** leave — it is read-only reporting of synced BambooHR data.

#### `portal_announcements` — admin-managed Dashboard content

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| title | Unicode(256) | no | | Limited inline HTML (bold/italic/underline/strike, links, lists) + emoji; sanitised on write (`nh3`). NVARCHAR so emoji/non-Latin persist. |
| subtitle | Unicode(4000) | no ("") | | Rich text |
| cta_label | Unicode(128) | no ("") | | |
| cta_url | String(1024) | no ("") | | |
| image_url | String(1024) | no ("") | | Served via `GET /dashboard/media/{filename}` |
| alt_text | Unicode(256) | no ("") | | Required whenever an image is set (WCAG) |
| display_area | String(16) | no ("News") | | `Hero` \| `News` |
| sort_order | Integer | no (0) | | |
| is_active | Boolean | no (true) | | |
| start_date / end_date | Date | yes | | Scheduling window |
| created_by_user_id / updated_by_user_id | Uuid | yes | **FK → users.id** | |
| attachment_url / attachment_name / attachment_mime | String(1024) / Unicode(256) / String(64) | no ("") | | Optional 1:1 PDF attachment |

#### `audit_events` — append-only action log

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| actor_user_id | Uuid | no | **FK → users.id**, indexed | |
| action | String(128) | no | indexed | e.g. `view_as.start`, `view_as.end`, `view_as.expired`, `sync_run.trigger`, `preassignment.convert`, `identity.email_updated`, `identity.duplicate_email_detected`, `derived_access.revoke`, `derived_access.reconciliation_failed`, `announcement.delete`, `data_explorer.view`, … |
| correlation_id | String(64) | no | indexed | Ties related events / a sync run together |
| target_type / target_id | String(64) | no ("") | | e.g. `user` / `<uuid>`, `sync_run` / `<id>`, `prospective_identity` / `<email>` |
| details | JSON | no ({}) | | Structured, non-secret context |

**Never mutated or deleted.**

#### `sync_runs` — one integration execution

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| id | Uuid | no | PK | |
| correlation_id | String(64) | no | unique, indexed | |
| status | String(16) | no ("RUNNING") | | `RUNNING` \| `SUCCESS` \| `FAILED` |
| mode | String(16) | no ("DRY_RUN") | | `DRY_RUN` \| `LIVE` |
| source | String(16) | no ("manual") | | `manual` \| `scheduled` |
| started_at / completed_at | DateTime(tz) | started no / completed yes | | |
| step_results | JSON | no ({}) | | Per-stage counts/status/sanitised failure |
| sanitized_error | String(2000) | no ("") | | API key scrubbed |

A **successful DRY_RUN persists no row** (its whole transaction, including this row, is rolled back). A FAILED run (either mode) does persist a row.

#### `sync_locks` — single-row mutual-exclusion lock

| Column | Type | Null | Key | Description |
|---|---|---|---|---|
| id | String(32) | no | **PK** | Always the literal `"bamboo_sync"` |
| locked_at | DateTime(tz) | yes | | NULL ⇒ free; a value older than 30 min ⇒ stale/reclaimable |
| locked_by | String(64) | no ("") | | `"scheduled"` or `"manual:<admin uuid>"` |

No `id` UUID / timestamps mixin — this table is deliberately minimal, with its own immediately-committed micro-transactions.

### 6.3 BambooHR ID vs Employee Number — which is authoritative

| Identifier | Source field | Used for | Never used for |
|---|---|---|---|
| **BambooHR ID** (`employees.bamboo_employee_id`) | BambooHR `id` (on every endpoint) | **The sole identity/lookup/upsert key** for an employee; supervisor resolution (`supervisorEId` → the supervisor's `bamboo_employee_id`) | — |
| **Employee Number** (`employees.employee_number`) | BambooHR standard `employeeNumber` | Human-facing display; `/staff` search | Matching or looking up an employee via the BambooHR API; joining relationships |
| **Manager Employee Number** (`employees.manager_employee_number`) | the *supervisor's own* `employeeNumber` | Display of "Reports To" | Any join/lookup — there is no "manager number" concept; a manager is just another employee |
| **Manager email** (`employees.manager_email`) | the supervisor's resolved `workEmail` | **Business-Partner access derivation** (matched against a user's verified login email) | Being trusted alone to grant access — a `DerivedAccessGrant` is still materialised and re-verified, bound to the Entra `oid` |
| **Client Manager email** (`client_managers.manager_email_normalized`) | BambooHR Client Details manager email | **Client-Manager access derivation** (only *which employees* a caller — already admin-approved for that client — can see) | Creating the Client Manager relationship itself (that must be an admin/pre-assignment grant) |

### 6.4 D6 — Entity-relationship model

The full model is 18 tables. For A4 readability it is shown as three domain diagrams (D6a identity & access, D6b client / employee / assignment, D6c leave, content & operations). Every table also carries `created_at` / `updated_at` (omitted below); the complete column list per table is §6.2. Cross-domain links: `derived_access_grants.client_id` / `employee_id` are plain UUIDs (no FK) pointing at D6b rows; `leave_*` rows in D6c reference `employees`, `clients` and `leave_types`; `audit_events.actor_user_id` and `portal_announcements.created_by_user_id` reference `users`.

#### D6a — Identity & access domain

```mermaid
erDiagram
    users ||--o{ user_client_assignments : "has"
    users ||--o{ manager_employee_assignments : "granted or revoked by"
    users ||--o{ derived_access_grants : "holds"
    users ||--o{ derived_access_suppressions : "subject or actor"
    users ||--o{ view_as_sessions : "actor or target"
    users ||--o{ portal_preassignments : "converted_user"
    user_client_assignments ||--o{ manager_employee_assignments : "team of (TEAM_SCOPED)"
    users {
        uuid id PK
        string entra_object_id UK "nullable"
        string email_normalized "index"
        bool is_portal_admin
        bool is_active
        datetime derived_access_reconciled_at
        bool needs_derived_reconcile
        datetime derived_access_quarantined_at
    }
    user_client_assignments {
        uuid id PK
        uuid user_id FK
        uuid client_id FK
        string assignment_type "CLIENT_USER or CLIENT_MANAGER or DIJI_CS"
        string manager_scope "CLIENT_WIDE or TEAM_SCOPED"
        string status "ACTIVE or REVOKED"
        string source "PORTAL"
    }
    manager_employee_assignments {
        uuid id PK
        uuid user_client_assignment_id FK
        uuid employee_id FK
        string status "ACTIVE or REVOKED"
    }
    derived_access_grants {
        uuid id PK
        uuid user_id FK
        string entra_object_id "binding evidence"
        string kind "BUSINESS_PARTNER or CLIENT_MANAGER"
        uuid client_id "no FK"
        uuid employee_id "no FK"
        string status "ACTIVE or REVOKED"
        string source_key UK
    }
    derived_access_suppressions {
        uuid id PK
        string suppression_key UK
        uuid user_id FK
        bool is_active
        uuid suppressed_by_user_id FK
    }
    portal_preassignments {
        uuid id PK
        string email_normalized "index"
        string intended_role
        string status "PENDING or APPROVED or CONVERTED or REJECTED"
        string mode "ADD only"
        uuid converted_user_id FK
    }
    view_as_sessions {
        uuid id PK
        uuid actor_user_id FK
        uuid target_user_id FK "nullable when PROSPECTIVE"
        string target_kind "PROVISIONED or PROSPECTIVE"
        string session_key_hash "SHA-256"
        datetime expires_at "TTL 30m"
    }
```

#### D6b — Client / employee / assignment domain

```mermaid
erDiagram
    clients ||--o{ employee_client_assignments : "engagement"
    clients ||--o{ client_managers : "has managers"
    employees ||--o{ employee_client_assignments : "assigned"
    employee_client_assignments ||--o{ employee_client_assignment_managers : "linked manager"
    client_managers ||--o{ employee_client_assignment_managers : "applies to"
    employees {
        uuid id PK
        string bamboo_employee_id UK
        string employee_number "index, not unique"
        string status "Active or Inactive or Terminated or Unknown"
        string manager_email "BP derivation key"
        string employment_lifecycle_state "ACTIVE or FUTURE_STARTER"
    }
    clients {
        uuid id PK
        string source_key UK "nullable"
        bool is_active
        string classification "external or dijital_team or internal_bench or needs_review"
        bool is_internal_bench "hard authz boundary"
    }
    employee_client_assignments {
        uuid id PK
        uuid employee_id FK
        uuid client_id FK
        string source_key UK
        string status "CURRENT or CLOSED"
    }
    client_managers {
        uuid id PK
        uuid client_id FK
        string manager_email_normalized "CM derivation key"
        string source_key UK
        bool is_active
    }
    employee_client_assignment_managers {
        uuid id PK
        uuid employee_client_assignment_id FK
        uuid client_manager_id FK
        string source_key UK
        bool is_current
    }
```

#### D6c — Leave, content & operations domain

```mermaid
erDiagram
    leave_types ||--o{ leave_balance_snapshots : "of type"
    leave_types ||--o{ leave_requests : "of type"
    employees ||--o{ leave_balance_snapshots : "balance"
    employees ||--o{ leave_requests : "request"
    leave_types {
        uuid id PK
        string bamboo_type_id UK
        string units
    }
    leave_balance_snapshots {
        uuid id PK
        uuid employee_id FK
        uuid client_id FK
        uuid leave_type_id FK
        date as_of_date
        numeric balance
    }
    leave_requests {
        uuid id PK
        uuid employee_id FK
        uuid client_id FK
        uuid leave_type_id FK
        string bamboo_request_id UK
        date start_date
        date end_date
    }
    portal_announcements {
        uuid id PK
        string title
        string display_area "Hero or News"
        bool is_active
        uuid created_by_user_id FK
    }
    audit_events {
        uuid id PK
        uuid actor_user_id FK
        string action "index"
        string correlation_id "index"
    }
    sync_runs {
        uuid id PK
        string correlation_id UK
        string status "RUNNING or SUCCESS or FAILED"
        string mode "DRY_RUN or LIVE"
        string source "manual or scheduled"
        json step_results
    }
    sync_locks {
        string id PK "always bamboo_sync"
        datetime locked_at "null means free"
        string locked_by
    }
```

---

## 7. Migration architecture

### 7.1 Alembic configuration

- **Config file:** `apps/api/alembic.ini`. **Migration package:** `database/migrations/` (`script_location` points there from `apps/api`). Templates: `script.py.mako`.
- **`database/migrations/env.py`** reads `get_settings().database_url` (i.e. the `DATABASE_URL` env var / `.env`) and, for **online** mode, **reuses the application's own engine** `app.core.db.engine` (so the managed-identity connect-listener and transient-resume retry attach automatically for Azure SQL). Offline mode (`--sql`) only needs a URL string.
- The URL is passed through `.replace("%", "%%")` before `config.set_main_option` because a real connection string routinely contains `%` (URL-encoded password chars) which configparser would otherwise treat as interpolation.
- **Cross-dialect:** every migration runs against **SQLite** (local + CI) and **Azure SQL / `mssql+pyodbc`** (Dev/UAT/Prod). `CONTRIBUTING.md` rules: use `op.batch_alter_table` for column/constraint changes; never emit `IS <literal>` (invalid T-SQL) — use `sa.true()` / `sa.false()`.

### 7.2 Current head and chain (verified — 20 migrations, single head)

**Head: `e2f3a4b5c6d7`.** CI enforces single-head on every PR (`alembic heads` piped to `grep -c '(head)'` must equal 1).

| # | Revision | Down-revision | File / purpose |
|---|---|---|---|
| 1 | `d85362a3e05a` | `None` | `..._initial_lean_launch_schema` — base schema |
| 2 | `d6af09e342e6` | `d85362a3e05a` | add `employees.manager_name` / `manager_email` |
| 3 | `ba3939136e14` | `d6af09e342e6` | add `clients.is_internal_bench` |
| 4 | `a1f2c3d4e5b6` | `ba3939136e14` | add `employees.mobile_phone` |
| 5 | `b2c3d4e5f6a7` | `a1f2c3d4e5b6` | add `portal_announcements.alt_text` + `updated_by_user_id` |
| 6 | `c3d4e5f6a7b8` | `b2c3d4e5f6a7` | add announcement attachment columns |
| 7 | `e4f5a6b7c8d9` | `c3d4e5f6a7b8` | add `clients.classification` |
| 8 | `f5a6b7c8d9e0` | `e4f5a6b7c8d9` | add `view_as_sessions` session binding (`session_key_hash`, `expires_at`) |
| 9 | `a7b8c9d0e1f2` | `f5a6b7c8d9e0` | add relationship `source` / effective-date / actor columns |
| 10 | `b8c9d0e1f2a3` | `a7b8c9d0e1f2` | add Reports-To (BP) identity + per-assignment Client Manager fields |
| 11 | `c9d0e1f2a3b4` | `b8c9d0e1f2a3` | add `client_managers` + `employee_client_assignment_managers` |
| 12 | `2c5cc1d1d955` | `c9d0e1f2a3b4` | add `employees.employee_number` + `manager_employee_number` |
| 13 | `f1a2b3c4d5e6` | `2c5cc1d1d955` | add `employees.employment_lifecycle_state` (future starters) |
| 14 | `a1b2c3d4e5f7` | `f1a2b3c4d5e6` | drop redundant `client_manager_*` text columns from `employee_client_assignments` |
| 15 | `b3c4d5e6f7a8` | `a1b2c3d4e5f7` | **drop `employee_bp_assignments` table** (Diji BP is now a derived/display concept) |
| 16 | `2f7a3e8f2f3b` | `b3c4d5e6f7a8` | add `sync_locks` table + `sync_runs.source` column |
| 17 | `c1d2e3f4a5b6` | `2f7a3e8f2f3b` | add `derived_access_grants`, `derived_access_suppressions`; preassignment provenance (`mode`, `converted_*`, `source`); `users.derived_access_reconciled_at` + `needs_derived_reconcile` |
| 18 | `c2d3e4f5a6b7` | `c1d2e3f4a5b6` | add `users.derived_access_quarantined_at` |
| 19 | `d1e2f3a4b5c6` | `c2d3e4f5a6b7` | widen `portal_announcements` text columns to `Unicode`/NVARCHAR (emoji-safe); dialect-sensitive (mssql drops/recreates auto-named DEFAULT constraints vs SQLite table rebuild) |
| 20 | `e2f3a4b5c6d7` | `d1e2f3a4b5c6` | `view_as_sessions`: relax `target_user_id` to NULL; add `target_kind` (`server_default 'PROVISIONED'`), `prospective_email_normalized`, `prospective_display_name` |

### 7.3 Upgrade procedure

Migrations are **applied out-of-band**, never on app startup (`apps/api/startup.sh` explicitly does not run them — multiple instances would race the same schema change). The standard path is `alembic upgrade head` from a maintenance host using the break-glass admin credential (**not** the least-privilege runtime login, which has no DDL rights).

Because reading the Key Vault `DATABASE_URL` from an operator machine is intentionally restricted, the release work used AAD-authenticated `sqlcmd` (`--authentication-method ActiveDirectoryAzCli`, the operator's own identity is the SQL server AAD admin) plus **guarded, transactional, existence-checked T-SQL** mirroring each migration's `upgrade()` body, or `alembic upgrade X:Y --sql` (offline) to generate the exact statements. See `docs/ENVIRONMENT_RELEASES.md` for the UAT/Prod specifics.

### 7.4 Rollback limitations

- `e2f3a4b5c6d7.downgrade()` **raises `RuntimeError`** if any `view_as_sessions` row has `target_user_id IS NULL` (a PROSPECTIVE session) — such rows must be ended/deleted first.
- `c1d2e3f4a5b6` / `c2d3e4f5a6b7` downgrades rely on `mssql_drop_default=True`.
- **Do not downgrade a populated Production schema where a downgrade would drop columns/tables holding data.** The safe recovery for a bad migration is a restore from the pre-migration copy / PITR (see §18), not a blind `alembic downgrade`.

### 7.5 Guarded migration practice & schema-drift handling

**Known failure mode, hit independently on UAT and Production during the 2026-08 release:** an environment's `alembic_version` was *stamped forward* (to `d1e2f3a4b5c6`) without the DDL of the intervening migrations (`c1d2e3f4a5b6`, `c2d3e4f5a6b7`) ever having run. `d1e2f3a4b5c6`'s own DDL *was* applied. The app then 500'd on the **first authenticated request** with `Invalid column name 'derived_access_reconciled_at'` in `get_or_provision_user`, while `/health/ready` still looked fine (it does not touch the affected columns).

**Lesson:** never trust a stamped `alembic_version` when promoting — verify the actual schema objects exist (`sys.columns` / `sys.tables`) before assuming a migration can be skipped.

**Fix pattern used both times:** guarded, transactional DDL — `IF OBJECT_ID(...) IS NULL` / `IF COL_LENGTH(...) IS NULL` around each object — mirroring the missing migration's `upgrade()`, with column shapes copied from a known-good environment (Dev). A full DB copy is taken before any Production schema change.

### 7.6 D14 — Migration lifecycle

```mermaid
flowchart TD
    A["Developer adds a model change"] --> B["alembic revision --autogenerate"]
    B --> C["Hand-edit for cross-dialect safety:<br/>batch_alter_table, no IS literal,<br/>downgrade raises if unsafe"]
    C --> D["Run locally on SQLite:<br/>upgrade and downgrade"]
    D --> E["PR: CI checks alembic heads is 1<br/>plus pytest and migration tests"]
    E -->|"merged to develop"| F["Deployed to Dev App Service:<br/>code only, no auto migrate"]
    F --> G["Operator runs alembic upgrade head<br/>on Dev SQL, out of band,<br/>break-glass credential"]
    G --> H{"Promote to UAT"}
    H --> I["VERIFY actual schema objects on UAT,<br/>not just alembic_version"]
    I -->|"drift found"| J["Guarded catch-up DDL:<br/>IF NOT EXISTS then mirror upgrade body"]
    I -->|"clean"| K["alembic upgrade head on UAT SQL"]
    J --> K
    K --> L{"Promote to Production"}
    L --> M["Take full DB copy first"]
    M --> N["VERIFY objects, guarded catch-up if needed,<br/>apply head DDL in one transaction"]
    N --> O["Restart API, confirm health and 401 not 500,<br/>no Invalid column in logs"]
    O --> P["Update docs/ENVIRONMENT_RELEASES.md"]
```

---

## 8. Business logic

For each rule below, the authoritative implementation file and its tests are named. "FLOW.md §n" references the project's original spec.

### 8.1 Active-employee enforcement

- **Rule:** the platform database holds **only confirmed-Active employees** (plus confirmed future starters — §8.3). Ordinary Inactive/Terminated/Unknown employees are never persisted.
- **Where:** decided at the source-normalisation layer (`app/integrations/bamboo/source.py`) using `app/services/employee_status.py` (`is_active_status`, `normalize_employee_status`, canonical vocabulary `Active`/`Inactive`/`Terminated`/`Unknown`; blank/unrecognised ⇒ `Unknown`, never "active"). Re-checked defensively in `sync/orchestrator.py` and every read surface via `Employee.status == ACTIVE_STATUS_CANONICAL`.
- **Tests:** `tests/integration/test_active_only_employee_insertion.py`, `tests/test_employee_status.py`.
- **Doc:** `docs/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md`.

### 8.2 Active-client enforcement & the internal-bench boundary

- **Rule:** `clients.classification ∈ {external, dijital_team, internal_bench, needs_review}` is the source of truth for the kind of client row. `is_internal_bench` is kept in lockstep. `CLIENT_USER` / `CLIENT_MANAGER` (external roles) **never** see an `internal_bench` or `needs_review` client — the assignment is skipped entirely in `compute_scope` and is not even observable via `/api/v1/me`. `DIJI_CS` / Portal Admin are unaffected.
- **Where:** `app/services/scope.py` (`_internal_bench_client_ids`, the `is_external_role and client_id in bench_client_ids` skip), `app/services/client_classification.py`, `app/repositories/clients.py`.
- **`is_active`** on clients is toggled by `sync_client_active_status_stage`.
- **Tests:** `tests/authorization/test_client_classification.py`, `test_multi_client_and_bench.py`.
- **Doc:** `docs/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md`, `docs/EMPLOYEE_CLIENT_MODEL.md`.

### 8.3 Future-starter handling

- **Rule:** an employee with a valid `hire_date` strictly later than the sync run's `as_of` date is `FUTURE_STARTER` — this **takes precedence over** a BambooHR "Active" status (a hire recorded as Active ahead of their start date still shows as a future starter). A `Terminated` status is never eligible for `FUTURE_STARTER` (checked before `hire_date`). `hire_date == as_of` is **not** a future starter ("future" is strictly greater-than). Only `ACTIVE` and `FUTURE_STARTER` are persistence-eligible.
- **Effect:** a future starter is **persisted** but excluded from leave/assignment eligibility (`active_employee_bamboo_ids` in the orchestrator excludes them; only `persistable_employee_bamboo_ids` includes them, and only for "seen this run" reconciliation).
- **Where:** `app/services/employment_lifecycle.py` (`resolve_employment_lifecycle_state`), consumed by `app/integrations/bamboo/source.py` and `sync/orchestrator.py`. Surfaced on `StaffListItem` / `StaffDetail` as `employment_lifecycle_state`.
- **Tests:** `tests/test_employment_lifecycle.py`, `tests/integration/test_future_starters.py`, `tests/authorization/test_future_starter_visibility.py`.

### 8.4 Employee↔client many-to-many assignments

- **Rule:** `employee_client_assignments` (`status ∈ {CURRENT, CLOSED}`) is the current+historical record; history is preserved (never hard-deleted). An employee can have several `CURRENT` rows (multi-client). Same-client duplicates are de-duped during sync (`_dedupe_current_assignments_by_client`).
- **`/staff` returns one row per visible employee-client assignment** — a multi-client employee visible via two clients produces two rows; `client_id` narrows to one; an employee with no visible CURRENT assignment (a future starter, or a caller whose scope hides every relationship) still produces exactly one row with blank client fields — never silently dropped.
- **Where:** `app/services/sync/stages.py::sync_employee_client_assignments_stage`, `app/repositories/employees.py`, `app/api/v1/staff.py`.
- **Tests:** `tests/integration/test_assignment_deduplication.py`, `tests/test_employee_client_assignments_repo.py`.

### 8.5 Business Partner derivation

- **Rule:** a user whose **verified normalised login email** equals `employees.manager_email` (BambooHR "Reports To") for one or more Active/future-starter employees is a derived **Business Partner** for exactly those employees. It grants **employee-level visibility only** — never those employees' client context, never their co-workers, never a hidden second client relationship. A pure BP therefore contributes nothing to `visible_client_ids`.
- **Materialisation:** reconciliation (`app/services/derived_access.py`) creates a `derived_access_grants` row (`kind=BUSINESS_PARTNER`, `source=BAMBOOHR_REPORTS_TO`, `source_key = derived:bp:<user>:<employee>`), bound to the user's Entra `oid`.
- **Read:** `compute_scope::_apply_derived_grants` folds ACTIVE BP grants into `visible_employee_ids` + `bp_derived_employee_ids` and sets `derived_business_partner=True` — **only** when `DERIVED_ACCESS_READ_ENABLED` is true and the user is not quarantined.
- **Tests:** `tests/authorization/test_derived_access_scope.py`, `tests/test_derived_access_reconcile.py`, `tests/authorization/test_client_manager_bamboo_derived_scope.py`.
- **Doc:** `docs/DERIVED_ACCESS_IMPLEMENTATION.md`, `docs/ROLE_RELATIONSHIP_ARCHITECTURE.md`, `docs/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md`.

### 8.6 Client Manager access

- **Portal / pre-assignment CM:** a `user_client_assignments` row (`CLIENT_MANAGER`). `CLIENT_WIDE` ⇒ all current employees of the client. `TEAM_SCOPED` ⇒ the union of explicit `manager_employee_assignments` rows **and** the BambooHR Client-Manager relationship for that exact client matched by the caller's verified email (`_bamboo_client_manager_employee_ids`). Zero rows from either source ⇒ **zero employees**, never the whole client.
- **Derived CM:** a `derived_access_grants` row (`kind=CLIENT_MANAGER`, always `TEAM_SCOPED`, `source_key = derived:cm:<user>:<client>`). Adds the client + exactly the employees currently linked through the BambooHR client-manager junctions (resolved live). **Never `CLIENT_WIDE`** — being the only known manager is not evidence of client-wide authority.
- **Important:** BambooHR data is never sufficient on its own to *create* the CM relationship — only to compute *which employees* a caller already approved for that client can see. The exception is a **derived** grant, which is materialised by reconciliation from the BambooHR junctions but is always `TEAM_SCOPED` and additively read only when the flag is on.
- **Where:** `app/services/scope.py` (`_team_scoped_employee_ids`, `_bamboo_client_manager_employee_ids`, `_apply_derived_grants`).
- **Tests:** `tests/authorization/test_matrix.py` cases 5–7, `test_client_manager_bamboo_derived_scope.py`, `tests/integration/test_client_managers_sync.py`.

### 8.7 Diji CS client scope

- **Rule:** `user_client_assignments` (`DIJI_CS`, `ACTIVE`) ⇒ current employees of the assigned client(s). Internal Dijital Team role — the internal-bench boundary does **not** hide clients from Diji CS. In `/api/v1/me`, `client_scope_kind` is `"assigned"` for Diji CS even with a single client (role-derived, not cardinality-derived).
- **Where:** `app/services/scope.py`, `app/api/v1/me.py::_client_scope_kind`.
- **Tests:** `tests/authorization/test_matrix.py` case 4, `test_me_client_scope_kind.py`.

### 8.8 Combined-role behaviour

`compute_scope` **unions** every active contribution. A user may be, at once, a Client User for client A, a Client Manager (team-scoped) for client B, and a derived Business Partner for a reporting line at client C. `/api/v1/me`'s `client_relationships[]` lists each (with `source` = `PORTAL` or `DERIVED_BAMBOOHR`); `is_business_partner` is true if any BP contribution exists; `client_scope_kind` follows a fixed precedence (`all` if admin → `assigned` if any Diji CS → `client` if any client relationship → `employee` → default `client`).

### 8.9 Leave visibility

- **Rule:** leave balances and requests are visible for exactly the employees in the caller's scope (`visible_employee_ids`, including `bp_derived_employee_ids`). The bulk endpoints (`/leave/team-balances`, `/leave/recent-requests`) and per-employee endpoints (`/staff/{id}/leave-*`) all apply the identical scope check; an out-of-scope employee id is `404`, indistinguishable from nonexistent.
- **Read-only:** the portal has **no** endpoint to create/approve/amend leave. Leave data is entirely BambooHR-synced (`leave_types`, `leave_balance_snapshots`, `leave_requests`).
- **Window:** `/leave/recent-requests` defaults to the last 90 days (`days=0` = full history). `duration_days` is an inclusive day count (`max(1, (end-start).days + 1)`).
- **Where:** `app/repositories/leave_reads.py`, `app/api/v1/leave.py`, `app/api/v1/staff.py`.
- **Tests:** `tests/authorization/test_leave_and_dashboard.py`, `test_leave_team_endpoints.py`, `test_manager_employee_number_and_leave_parity.py`.

### 8.10 Holiday-calendar selection

- **Rule:** `GET /calendar/holidays` returns the calendar from `PUBLIC_HOLIDAY_ICS_URL` (default `https://www.officeholidays.com/ics/sri-lanka`) for the requested `year`. **Identical for every caller** regardless of role/client — this is the one endpoint that opts into `Cache-Control: public`. `Employee.public_holiday_calendar` (per-engagement) is a display field on `StaffDetail`, not used to vary this endpoint.
- **Where:** `app/services/calendar_holidays.py` (fetch + parse + in-process cache), `app/api/v1/calendar.py`.
- **Tests:** `tests/test_calendar_holidays.py`, `tests/authorization/test_calendar.py`.
- **Doc:** `docs/CALENDAR_PARITY.md` (legacy proxied the same feed via a Power Automate URL with a hardcoded SAS secret; V2 fetches it directly, server-side, no secret).

### 8.11 Dashboard / news behaviour

- **Rule:** `GET /dashboard` returns `hero[]` (announcements with `display_area=Hero`) and `news[]` (`display_area=News`), active and within any `start_date`/`end_date` window, sorted by `sort_order`. **Portal-wide** — not scoped by client. Admins manage them via `/admin/announcements` CRUD; rich text is sanitised on write (`nh3`), images/attachments stored via `content_storage.py`.
- **Frontend:** the News section renders an auto-advancing featured-story carousel (fixed interval; prev/next; pagination dots or an "x of y" counter; a pause/play control; auto-pause on tab hidden and when `prefers-reduced-motion`; ArrowLeft/ArrowRight while focused) plus a "Latest" list; safe for 0/1/many posts.
- **Metric cards** on the Dashboard use `/api/v1/me` counts (`visible_client_count`, `visible_employee_count`, `represented_client_count`) — for an admin these are computed against all active clients/employees, not the (empty) literal scope set.
- **Where:** `app/api/v1/dashboard.py`, `app/repositories/announcements.py`, `apps/web/components/DashboardView.tsx`.
- **Doc:** `docs/UI_PARITY.md`, `docs/DASHBOARD_VISIBILITY_MATRIX.md`.

### 8.12 Provisioning, pre-assignment conversion, identity refresh

- **`get_or_provision_user(oid, email, name)`** (`app/services/provisioning.py`): `entra_object_id` is the sole identity anchor. If a row exists for the `oid`, it is always returned (email is never used to re-match). `_refresh_identity` keeps `email`/`email_normalized` current from the verified token — a **changed** verified email is applied, audited `identity.email_updated`, flags `needs_derived_reconcile`, and **quarantines** derived access until a clean reconcile. `display_name` is backfilled only when blank. A brand-new user with a blank email is rejected (`ValueError`).
- **Duplicate email:** `email_normalized` is indexed, not unique; if a new `oid` carries an address another provisioned user already has, **both** users are quarantined and `identity.duplicate_email_detected` is audited.
- **Pre-assignment conversion** (`_maybe_convert_preassignment`): the most recent PENDING/APPROVED `portal_preassignments` for the normalised email is converted **exactly once**, for both new and existing users. Only `mode=ADD` is honoured. `PORTAL_ADMIN` intent sets `is_portal_admin=True` (the decision was already made by an admin who created the row). A client role resolves its `client_id_hint` to a real active client via `resolve_preassignment_client_hint`; an unresolvable hint consumes the intent (status → `CONVERTED`) but creates no relationship. `CLIENT_MANAGER` from a pre-assignment → `CLIENT_WIDE`.
- **Tests:** `tests/test_get_current_user.py`, `tests/authorization/test_relationship_source.py`, `tests/test_portal_admin_bootstrap.py`, `tests/authorization/test_prospective_scope.py`.

### 8.13 Prospective (pre-login) preview

- **`compute_prospective_scope(db, email_normalized)`** computes what a **never-logged-in** identity's `Scope` *would* be on first login, straight from the authoritative source relationships (`_desired_bp_employee_ids`, `_desired_cm_client_ids`, `_bamboo_client_manager_employee_ids`) **and** the same pre-assignment resolution the real first-login path uses — so a preview equals the eventual real login for the same source relationship (asserted by the Task-5 parity tests).
- **Fail-closed:** blank/malformed email → ineligible; ambiguous email (≥2 provisioned users share it) → ineligible; a `PORTAL_ADMIN`-only pre-assignment → ineligible (`portal_admin_preview_unsupported`); no source relationship at all → ineligible (`no_effective_scope`). An ineligible result is **never** returned as a fake empty-but-eligible scope.
- **Used by:** `POST /admin/view-as` with `target_email` that does not resolve to a real user (§10.5), and `GET /admin/view-as/candidates`.
- **Tests:** `tests/authorization/test_prospective_scope.py`, `test_prospective_view_as_api.py`.

### 8.14 Provisioned vs "not-yet-signed-in" users

- **Provisioned** = a `users` row exists (created on first Entra login). Can be a real View-As target; appears in `/admin/users`.
- **Not-yet-signed-in (prospective)** = no `users` row, but a supported source relationship (BP via `manager_email`, CM via `client_managers`, or a non-admin pre-assignment) resolves. Can be *previewed* via a PROSPECTIVE View-As session; nothing is ever written to `users` or `derived_access_grants` by such a session.

### 8.15 Role-derived navigation

Frontend-only: the **Admin** nav item is shown only when `me.is_portal_admin`; the role label in `UserMenu` is derived from `me`. This is **cosmetic** — the API independently enforces every `/admin/*` route with `require_portal_admin`.

### 8.16 Data deduplication

- **Employees / clients / leave / assignments:** upserted on a natural / `source_key` key by the repositories, so a re-run yields "updated", never "created" (idempotency by construction). `client_managers.source_key` is email-based when an email is available, else scoped to the originating Client Details row.
- **Same-client assignment duplicates:** `_dedupe_current_assignments_by_client` collapses them during the assignment stage.
- **Client name resolution:** `app/integrations/bamboo/upsert_rules.py` (`resolve_client_name`, `normalize_key`, bench fallback).
- **Tests:** `tests/integration/test_assignment_deduplication.py`, `tests/test_bamboo_upsert_rules.py`, `tests/integration/test_sync.py` (case 14: "repeated sync does not duplicate records").

### 8.17 Read-only vs write-capable functions

| Write-capable (all Portal-Admin-only, all audited, all blocked during View-As) | Read-only for everyone |
|---|---|
| Grant/revoke `user_client_assignments`; add/revoke team members; create/patch pre-assignments; create/lift derived-access suppressions; reconcile one user's derived access (`dry_run=false` needs the flag); announcement CRUD + media/attachment upload; activate/deactivate a user; **trigger a LIVE BambooHR sync** (needs `ENABLE_BAMBOO_SYNC_WRITES`); start/end View-As | Everything else — `/me`, `/staff*`, `/leave*`, `/calendar*`, `/dashboard*`, all `GET /admin/*`, the Data Explorer, sync-run history, derived-access dry-run/orphans |

The portal **never** writes to BambooHR, and **never** writes leave data.

---

## 9. Role-based access control

### 9.1 Model summary

- **Authentication** is by Microsoft Entra (the API validates the JWT). **Authorization** is entirely `app/services/scope.py::compute_scope(db, user) -> Scope`, consulted through `get_scope` on every protected route — **no endpoint computes its own scope**. (`FLOW.md` §5, §21: "Entra authenticates, FastAPI authorizes".)
- **One global role:** `users.is_portal_admin` (boolean). Everything else is a **relationship**, not a role name: `user_client_assignments` rows (`CLIENT_USER` / `CLIENT_MANAGER` / `DIJI_CS`), `manager_employee_assignments` rows (team members), and materialised `derived_access_grants` (`BUSINESS_PARTNER` / `CLIENT_MANAGER`).
- **"Business Partner" and "Client Manager (derived)" are not stored roles** — they are computed from BambooHR source data and materialised as provenance-bearing grants (§8.5–§8.6).
- Fail-closed everywhere: no relationship ⇒ empty scope (never global data); a team-scoped manager with no team ⇒ zero employees; an inactive/revoked relationship contributes nothing; a caller-supplied `client_id`/`q` can only **narrow**, never widen.

### 9.2 Identity claims used

From the validated Entra access token (`app/core/security.py`, `app/services/provisioning.py`):

| Claim | Use |
|---|---|
| `oid` (or `sub`) | The identity anchor → `users.entra_object_id`. Required; missing ⇒ 401 `missing_object_id`. |
| `preferred_username` → `email` → `upn` → `unique_name` (first non-blank) | Resolves the verified email → `users.email` / `email_normalized`. Missing all ⇒ 401 `missing_email_claim`. |
| `name` | `users.display_name` (backfill only). |
| `aud` | Must be in the accepted-audience list (`ENTRA_API_AUDIENCE` + `ENTRA_ACCEPTED_AUDIENCES`). |
| `iss` | Must be in `ENTRA_ALLOWED_ISSUERS` (tenant-scoped v1 + v2 issuers). |
| `scp` | Must contain `ENTRA_REQUIRED_SCOPE` (default `access_as_user`) when set. |
| `exp` / `nbf` | Verified by `jose.jwt.decode`. |

### 9.3 Roles & scope granted (verified — supersedes the stale `docs/AUTHORIZATION_MATRIX.md`, which still references the removed `employee_bp_assignments`)

| Role / relationship | Storage | Scope granted |
|---|---|---|
| Portal Admin | `users.is_portal_admin = true` | Global read; the `/admin` area; controlled View-As. Every admin action is audited. Counts in `/me` are computed against all active clients/employees. |
| Client User | `user_client_assignments` (`CLIENT_USER`, `ACTIVE`) | Current employees of the assigned client(s). |
| Client Manager — client-wide | `user_client_assignments` (`CLIENT_MANAGER`, `manager_scope=CLIENT_WIDE`, `ACTIVE`) | Current employees of the assigned client(s). |
| Client Manager — team-scoped | as above with `manager_scope=TEAM_SCOPED` + explicit `manager_employee_assignments` and/or a matching BambooHR client-manager junction | Only those explicit/junction employees; **zero ⇒ zero**, never the whole client. |
| Diji CS | `user_client_assignments` (`DIJI_CS`, `ACTIVE`) | Current employees of the assigned client(s); internal role — internal-bench boundary does not apply. |
| Business Partner (derived) | `derived_access_grants` (`BUSINESS_PARTNER`, `ACTIVE`) — materialised from `employees.manager_email` matching the user's verified email | The specific employees only — never their client, co-workers, or a second client relationship. Read only when `DERIVED_ACCESS_READ_ENABLED` and not quarantined. |
| Client Manager (derived) | `derived_access_grants` (`CLIENT_MANAGER`, `TEAM_SCOPED`, `ACTIVE`) — from the BambooHR client-manager junctions | The client + exactly the currently-linked employees (resolved live). Never client-wide. Same flag/quarantine gate. |
| Prospective (not signed in) | no `users` row; a supported source relationship resolves | No effective access until first login; **previewable** via a PROSPECTIVE View-As session (nothing is written). |
| Authenticated, no relationship | `users` row, no active relationship | Empty scope. |

### 9.4 Access matrix (capability × role)

Y = permitted; N = not permitted / empty result; scope = permitted but limited to the caller's own scope.

| Capability | Standard user | Client Manager | Business Partner (derived) | Diji CS | Portal Admin | While View-As active (as target) |
|---|---:|---:|---:|---:|---:|---:|
| Sign in (Entra) | Y | Y | Y | Y | Y | n/a |
| `GET /me` | Y | Y | Y | Y | Y | Y (returns the target's scope) |
| Dashboard (`/dashboard`) | Y | Y | Y | Y | Y | Y |
| Assigned Team list (`/staff`) | scope | scope | scope (their reports only, no client context) | scope | Y (all) | scope of target |
| Employee detail / photo / leave (`/staff/{id}/*`) | scope | scope | scope | scope | Y | scope of target |
| Team leave (`/leave/*`) | scope | scope | scope | scope | Y | scope of target |
| Calendar (`/calendar/holidays`) | Y | Y | Y | Y | Y | Y |
| See **Admin** nav item | N | N | N | N | Y | N |
| Any `GET /admin/*` | N (403) | N (403) | N (403) | N (403) | Y | **N (403)** — actor is still the admin, but admin reads are allowed; **mutations 403 while View-As** |
| Grant/revoke relationships, pre-assignments, suppressions, announcement CRUD, user activate/deactivate | N | N | N | N | Y | **N (403 — `require_no_active_view_as`)** |
| Start/End View-As | N | N | N | N | Y | Start N (one active session per admin); End Y |
| Trigger BambooHR **dry-run** sync | N | N | N | N | Y | **N (blocked while View-As)** |
| Trigger BambooHR **LIVE** sync | N | N | N | N | Y (only if `ENABLE_BAMBOO_SYNC_WRITES`) | N |
| Data Explorer | N | N | N | N | Y (read-only, each view audited) | N (mutation guard doesn't apply, but it's an admin GET — allowed to the admin, not the target) |

> **Frontend visibility is not a security boundary.** Every row above is enforced server-side in the API. The `/admin` page renders for any authenticated user; the API returns `403` to a non-admin on every `/admin/*` call.

### 9.5 D8 — Authorization / access-decision workflow

```mermaid
flowchart TD
    REQ["Request to a protected route"] --> HASTOK{"Bearer token present?"}
    HASTOK -->|"no"| DEV{"env is dev AND X-Dev-User-Email?"}
    DEV -->|"no"| R401A["401 missing_bearer_token"]
    DEV -->|"yes"| DEVU["resolve seeded user by email"]
    HASTOK -->|"yes"| VAL["decode_and_validate_token:<br/>signature, exp, aud, iss, scp"]
    VAL -->|"fail"| R401B["401 with stable error_code"]
    VAL -->|"ok"| EMAIL["resolve verified email claim"]
    EMAIL -->|"blank"| R401C["401 missing_email_claim"]
    EMAIL -->|"ok"| PROV["get_or_provision_user by oid;<br/>convert preassignment on first login"]
    DEVU --> ACT
    PROV --> ACT{"user.is_active?"}
    ACT -->|"no"| R401D["401 account_deactivated"]
    ACT -->|"yes"| RECON["throttled login-time derived-access reconcile"]
    RECON --> VA{"X-View-As-Session matches an active session?"}
    VA -->|"yes, PROVISIONED"| EFF["effective_user is target;<br/>scope is compute_scope(target)"]
    VA -->|"yes, PROSPECTIVE"| PRO["scope is compute_prospective_scope(email);<br/>fail-closed to empty non-admin"]
    VA -->|"no"| SELF["effective_user is caller;<br/>scope is compute_scope(caller)"]
    EFF --> ADMINCHK
    PRO --> ADMINCHK
    SELF --> ADMINCHK{"route needs Portal Admin?"}
    ADMINCHK -->|"yes and not admin"| R403A["403 Portal Admin role required"]
    ADMINCHK -->|"mutating admin route while View-As active"| R403B["403 disabled while View-As"]
    ADMINCHK -->|"checks pass"| HANDLER["Handler runs; every query filtered by Scope"]
    HANDLER --> RESP["Response + X-Correlation-Id + Cache-Control"]
```

### 9.6 D9 — Access-scope derivation workflow (`compute_scope`)

```mermaid
flowchart TD
    START["compute_scope(db, user)"] --> ADMIN{"user.is_portal_admin?"}
    ADMIN -->|"yes"| GLOBAL["Scope(is_portal_admin true);<br/>global data handled per-endpoint"]
    ADMIN -->|"no"| REL["Load ACTIVE user_client_assignments"]
    REL --> BENCH["Load internal_bench and needs_review client ids"]
    REL --> LOOP{"for each active assignment"}
    LOOP -->|"CLIENT_USER or DIJI_CS"| ADD1["add client to visible_client_ids;<br/>add current employees of that client"]
    LOOP -->|"CLIENT_MANAGER client-wide"| ADD2["add client and all current employees"]
    LOOP -->|"CLIENT_MANAGER team-scoped"| ADD3["add client;<br/>explicit manager_employee_assignments<br/>plus matched BambooHR client-manager junctions"]
    LOOP -->|"external role and bench or needs_review client"| SKIP["skip entirely;<br/>not even in client_relationships"]
    ADD1 --> DERIVED
    ADD2 --> DERIVED
    ADD3 --> DERIVED
    DERIVED{"DERIVED_ACCESS_READ_ENABLED<br/>and user not quarantined?"}
    DERIVED -->|"no"| DONE["return Scope"]
    DERIVED -->|"yes"| GRANTS["Load ACTIVE derived_access_grants for user"]
    GRANTS -->|"kind CLIENT_MANAGER, non-bench client"| DCM["add client and live junction employees;<br/>always team-scoped"]
    GRANTS -->|"kind BUSINESS_PARTNER"| DBP["add employee to visible and bp_derived;<br/>set derived_business_partner true;<br/>no client added"]
    DCM --> DONE
    DBP --> DONE
```

### 9.7 Where enforcement lives

| Layer | Enforcement |
|---|---|
| Frontend | **None** (visibility only). `AuthGate` blocks unauthenticated rendering; the Admin nav item is hidden for non-admins; the `/admin` page still renders and its API calls fail with 403. |
| API — authentication | `get_current_user` (every protected route) — Entra JWT validation, provisioning, `is_active`. |
| API — impersonation | `get_active_view_as_session` / `get_effective_user` / `get_scope` — session-key-bound; fail-closed for prospective. |
| API — authorization (data) | `compute_scope` + per-repository query filters; 404 (not 403) for out-of-scope ids. |
| API — authorization (admin) | `require_portal_admin` on every `/admin/*` route; `require_no_active_view_as` on every **mutating** admin route. |
| Audit | `audit_events` rows for every admin mutation, View-As start/end/expiry, identity events, sync triggers, Data Explorer views. |

---

## 10. Portal Admin architecture

### 10.1 Scope of the admin surface

All admin functionality lives under `apps/api/app/api/v1/admin.py` (`APIRouter(prefix="/admin", tags=["admin"])`) plus `data_explorer.py` (`prefix="/admin/data-explorer"`). **Every** route carries `Depends(require_portal_admin)`; every **mutating** route additionally carries `Depends(require_no_active_view_as)`. The frontend surface is `apps/web/app/admin/page.tsx` → `apps/web/components/AdminView.tsx` (tabbed: Users & Access, Pre-assignments, Team assignments, Derived Access, Announcements, Data Synchronization, Data Explorer, View-As).

### 10.2 Admin capability groups (verified route families)

| Group | Representative routes | Notes |
|---|---|---|
| Users & access | `GET /admin/users`, `GET /admin/users/{id}`, `POST /admin/users/{id}/activate`, `POST /admin/users/{id}/deactivate`, `GET/POST/DELETE /admin/users/{id}/client-assignments` | `is_active=false` ⇒ that user's next request is `401 account_deactivated`. Grants/revokes write `user_client_assignments` with `source=PORTAL`, actor + timestamp. |
| Team assignments | `GET/POST/DELETE /admin/users/{id}/team` (`manager_employee_assignments`) | Only meaningful for a `TEAM_SCOPED` Client Manager. |
| Pre-assignments | `GET/POST/PATCH /admin/preassignments` | Creates a `portal_preassignments` row (`mode=ADD`, `status=PENDING`, `source=ADMIN`) that is converted on the target's first login (§8.12). `PORTAL_ADMIN` intent supported. |
| Derived access | `GET /admin/derived-access/grants`, `GET /admin/derived-access/dry-run`, `GET /admin/derived-access/orphans`, `POST /admin/derived-access/reconcile` (`{user_id, dry_run}`), `POST/DELETE /admin/derived-access/suppressions` | `dry_run=false` reconcile requires `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` (else 403). Suppressions permanently block a specific derived grant from being re-created. |
| Announcements | `GET/POST/PATCH/DELETE /admin/announcements`, media/attachment upload | Rich text sanitised with `nh3` on write; media via `content_storage.py` (Azure Blob / local). |
| Data Synchronization | `POST /admin/sync-runs` (`{dry_run: bool=false}`), `GET /admin/sync-runs`, `GET /admin/sync-runs/{id}` | See §11.6. |
| Data Explorer | `GET /admin/data-explorer/tables`, `GET /admin/data-explorer/tables/{key}` | 13-table allow-list, curated columns, no reflection, every view audited (`data_explorer.view`). Read-only. |
| View-As | `POST /admin/view-as`, `POST /admin/view-as/end`, `GET /admin/view-as/current`, `GET /admin/view-as/candidates` | See §10.4–§10.6. |

### 10.3 Audit trail

Every admin mutation appends an `audit_events` row (`append-only`; no update/delete path in code). Event types include `user.activated` / `user.deactivated`, `client_assignment.granted` / `.revoked`, `team_assignment.*`, `preassignment.created` / `.updated`, `derived_access.suppressed` / `.unsuppressed` / `.reconciliation_failed`, `announcement.*`, `sync_run.trigger`, `view_as.start` / `.end` / `.expired`, `identity.email_updated` / `.duplicate_email_detected`, `data_explorer.view`. Each row records `actor_user_id`, `event_type`, `details` (JSON), `created_at`. The timeline is surfaced read-only in the admin UI.

### 10.4 View-As (impersonation) — model

- **Storage:** `view_as_sessions` — `admin_user_id`, `target_user_id` (nullable — NULL ⇒ prospective), `target_kind` (`PROVISIONED` | `PROSPECTIVE`), `prospective_email_normalized`, `prospective_display_name`, `session_key_hash` (SHA-256 hex of a `secrets.token_urlsafe(32)` key returned **once** at creation), `expires_at`, `created_at`, `ended_at`.
- **TTL:** `VIEW_AS_SESSION_TTL_MINUTES = 30`. Expiry is lazy — `get_active_view_as_session` closes an expired row on next use and audits `view_as.expired`.
- **One active session per admin** — `POST /admin/view-as` returns `409` if the admin already has an unexpired, un-ended session.
- **Transport:** the client sends the raw key in `X-View-As-Session` on every request it wants impersonated; the server hashes and compares with `hmac.compare_digest`. No cookie, no server session store beyond the row.
- **Guard:** while a session is active, every mutating admin route returns `403` ("This action is disabled while View-As is active. Exit View-As to make changes.") via `require_no_active_view_as`. Admin **reads** remain available to the admin.

### 10.5 View-As — request flow

`POST /admin/view-as` accepts **exactly one** of `target_user_id` or `target_email`.

- `target_user_id` (or `target_email` that resolves to a provisioned `users` row) → **PROVISIONED** session. `scope = compute_scope(target)`; the admin sees precisely what that user sees.
- `target_email` that does **not** resolve to a user, but `compute_prospective_scope` finds a supported source relationship → **PROSPECTIVE** session. `scope = compute_prospective_scope(email)`; nothing is written to `users` / `derived_access_grants`. A `PORTAL_ADMIN`-only pre-assignment target is refused (`portal_admin_preview_unsupported`).
- Neither → `404` / ineligible.

### 10.6 D10 — View-As lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant A as Admin (browser)
    participant API as FastAPI admin router
    participant DB as Azure SQL
    A->>API: POST /admin/view-as with target_user_id or target_email
    API->>API: require_portal_admin then require_no_active_view_as
    API->>DB: existing active session for this admin?
    DB-->>API: none
    alt target resolves to a users row
        API->>DB: compute_scope(target)
        API->>DB: INSERT view_as_sessions kind PROVISIONED, session_key_hash, expires_at plus 30m
    else target_email has a supported source relationship only
        API->>API: compute_prospective_scope(email), fail-closed
        API->>DB: INSERT view_as_sessions kind PROSPECTIVE, target_user_id NULL, prospective fields
    end
    API->>DB: INSERT audit_events view_as.start
    API-->>A: 201 with session_key shown once, target summary, expires_at
    loop each impersonated request within 30 min
        A->>API: GET /api/v1/... with header X-View-As-Session
        API->>DB: hash(key) equals session_key_hash and not expired?
        alt valid
            API->>API: effective scope is target or prospective, mutations return 403
            API-->>A: 200 data as the target sees it
        else expired
            API->>DB: UPDATE view_as_sessions ended_at now, INSERT audit_events view_as.expired
            API-->>A: 200 as the admin, impersonation dropped
        end
    end
    A->>API: POST /admin/view-as/end
    API->>DB: UPDATE view_as_sessions ended_at now, INSERT audit_events view_as.end
    API-->>A: 204
```

### 10.7 Portal Admin bootstrap

The first Portal Admin is established via a pre-assignment with `PORTAL_ADMIN` intent (created by a seed/CLI path in a non-prod environment, or by an existing admin). On that identity's first Entra login, `_activate_preassignment` sets `is_portal_admin=true`. There is no "become admin" self-service route. Covered by `tests/test_portal_admin_bootstrap.py`.

---

## 11. BambooHR synchronization

### 11.1 Purpose and direction

The portal is a **read-only downstream consumer** of BambooHR. Sync **imports** employees, their Reports-To (BP) and Client-Manager relationships, client/company records, and leave (types, balances, requests). It **never writes to BambooHR** and it **never lets a portal user edit synced data**.

### 11.2 Triggers

| Trigger | Path | Mode |
|---|---|---|
| Scheduled | APScheduler `BackgroundScheduler`, `CronTrigger(hour="0,6,12,18", minute=0, tz=UTC)`, `JOB_ID="bamboo_sync"`, `max_instances=1`, `coalesce=True`. One scheduler per gunicorn worker; `sync_locks` gives cross-worker/cross-instance mutual exclusion. | `MODE_LIVE` if `ENABLE_BAMBOO_SYNC_WRITES` else `MODE_DRY_RUN` (scheduler **silently downgrades**). |
| Manual (admin) | `POST /api/v1/admin/sync-runs { dry_run }` → `trigger_sync` → `run_full_sync(..., source=SOURCE_MANUAL)`. | `dry_run=true` ⇒ `MODE_DRY_RUN`; `dry_run=false` ⇒ `MODE_LIVE`, **hard-refused with 403 unless `ENABLE_BAMBOO_SYNC_WRITES`** (manual path refuses rather than downgrading). |

`BAMBOO_SYNC_INTERVAL_HOURS` is **legacy/ignored** — the schedule is the fixed 4×/day cron.

### 11.3 Locking

`app/services/sync/lock.py` — `sync_locks` single row `id="bamboo_sync"`. `try_acquire_sync_lock` is an atomic compare-and-set (acquire commits immediately); `STALE_AFTER = 30 min` lets a crashed run's lock be reclaimed. The lock is taken **before** the dry/live branch — a dry run also holds it. A second trigger while held ⇒ `409` (no queue, no retry).

### 11.4 Stage order (`app/services/sync/orchestrator.py::run_full_sync`)

Fixed order, each stage `db.flush()` so counts/would-be IDs are real:

1. `sync_leave_types_stage`
2. `sync_clients_stage` (upsert companies/clients; classification via `client_classification.py`)
3. `sync_employees_stage` (Active + future-starter only; `employee_status` canonicalisation; `employment_lifecycle`)
4. `sync_employee_client_assignments_stage` (many-to-many; `_dedupe_current_assignments_by_client`)
5. `sync_client_managers_stage` (`client_managers` + `employee_client_assignment_managers` junctions)
6. `sync_leave_balances_stage`, `sync_leave_requests_stage`
7. `reconcile_missing_employees_stage` — **LIVE only** (`skipped_dry_run` otherwise). Employees no longer seen ⇒ `status=Inactive` + assignment closures. **Guard:** aborts if it would deactivate >50 % of the roster, or if the fetch returned zero employees.
8. `_reconcile_stale_client_managers`, `sync_client_active_status_stage` (flips `clients.is_active`)
9. `purge_confirmed_inactive_employees_stage` — **LIVE only**, physical `DELETE` of confirmed-inactive employees + dependents; gated on `SYNC_PHYSICAL_PURGE_ENABLED` (default true) **and** a non-null actor.
10. `reconcile_derived_access_stage` — gated on `sync_input.derived_access_reconcile_enabled` (`DERIVED_ACCESS_SYNC_RECONCILE_ENABLED`); otherwise reported `{"status":"disabled"}`. In DRY_RUN it runs read-only and reports proposed changes.

### 11.5 DRY_RUN vs LIVE semantics

| | DRY_RUN | LIVE |
|---|---|---|
| Data stages | run, `flush()` for real counts | run, `flush()` |
| Reconcile / purge stages | `{"status":"skipped_dry_run"}` | run (with guards) |
| Derived-access stage | read-only proposal (if flag on) | applied (soft-revoke only, never delete; respects suppressions) |
| End of run | `db.rollback()` — **nothing persists**; response is a transient `SyncRun` with `status=SUCCESS`, `step_results`, **no `id`** | `db.commit()` — real `sync_runs` row with `id`, visible in runs table + audit timeline |
| Audit | exactly one `sync_run.trigger` (`details.mode=DRY_RUN`) | exactly one `sync_run.trigger` (`details.mode=LIVE`) |
| On mid-run error | **does** persist a `FAILED` `sync_runs` row (the `except` path commits) | same |
| Lock | acquired + released | acquired + released |

### 11.6 Error handling

- BambooHR fetch failure ⇒ `502`, message passed through `sanitize_bamboo_error` (strips URLs/keys/PII).
- BambooHR not configured (`BAMBOO_COMPANY_DOMAIN` / `BAMBOO_API_KEY` blank) ⇒ `400`.
- Transient Azure SQL `40613` / resume ⇒ `db_retry` wrapper retries with backoff.
- A run that raises after starting ⇒ `FAILED` `sync_runs` row with the sanitised error + partial `step_results`.

### 11.7 Field mapping (verified from `app/integrations/bamboo/source.py` / `mappers.py`)

| Portal field | BambooHR source | Notes |
|---|---|---|
| `employees.source_key` | BambooHR employee `id` | Immutable upsert key. Distinct from `employee_number`. |
| `employees.employee_number` | BambooHR `employeeNumber` field | Human-facing; also `manager_employee_number` for the Reports-To person. |
| `employees.full_name` / `first_name` / `last_name` / `display_name` | `displayName` / `firstName` / `lastName` | |
| `employees.work_email` / `personal_email` | `workEmail` / `homeEmail` | `work_email` normalised for matching. |
| `employees.mobile_phone` | `mobilePhone` | |
| `employees.job_title` | `jobTitle` | |
| `employees.department` | `department` | |
| `employees.location` | `location` | |
| `employees.hire_date` | `hireDate` | Drives `employment_lifecycle_state` (future starter if `> as_of`). |
| `employees.status` | `status` | Canonicalised via `employee_status.py` (`Active`/`Inactive`/`Terminated`/`Unknown`). |
| `employees.manager_name` / `manager_email` | Reports-To lookup (per-employee call, `REPORTS_TO_MAX_WORKERS=5`) | `manager_email` is the **Business Partner derivation key** (matched against a user's verified login email). |
| `employees.public_holiday_calendar` | Client Details custom field | Display only on `StaffDetail`. |
| `clients` rows | BambooHR companies / Client Details (`CLIENT_DETAILS_MAX_WORKERS=8`) | Name resolution via `upsert_rules.resolve_client_name`; classification `external` / `dijital_team` / `internal_bench` / `needs_review`. |
| `client_managers` + `employee_client_assignment_managers` | Client Details "Client Manager" relationship | `source_key` email-based when an email exists, else scoped to the Client Details row. Basis for **derived Client Manager** grants. |
| `leave_types` | BambooHR time-off types | |
| `leave_balance_snapshots` | BambooHR balance calculation per employee | |
| `leave_requests` | BambooHR time-off requests | `duration_days = max(1, (end-start).days + 1)`. Read-only in the portal. |

BambooHR **field IDs** used to address custom fields are tenant configuration, **not secrets**. The only credentials are `BAMBOO_COMPANY_DOMAIN` and `BAMBOO_API_KEY` (Key Vault).

### 11.8 D11 — BambooHR sync sequence

```mermaid
sequenceDiagram
    autonumber
    participant T as Trigger (cron or admin POST /sync-runs)
    participant O as run_full_sync orchestrator
    participant L as sync_locks row
    participant B as BambooHR API (read only)
    participant DB as Azure SQL
    T->>O: SyncInput with mode, source, flags
    O->>L: try_acquire_sync_lock bamboo_sync (stale over 30m reclaimable)
    alt lock held by another run
        L-->>O: no
        O-->>T: 409 sync already running
    else acquired, self-commit
        L-->>O: yes
        O->>B: fetch employees, reports-to, client details, companies, leave
        alt fetch fails
            B-->>O: error
            O->>DB: INSERT sync_runs status FAILED with sanitized error
            O->>L: release_sync_lock
            O-->>T: 502 sanitized
        else fetch ok
            B-->>O: datasets
            O->>DB: stages 1 to 6 upserts, flush, idempotent source_key
            alt MODE_LIVE
                O->>DB: reconcile missing (50 percent guard), stale CMs, client is_active, purge
                O->>DB: reconcile derived access if flag, soft revoke only
                O->>DB: COMMIT and INSERT sync_runs status SUCCESS with id
            else MODE_DRY_RUN
                O->>DB: reconcile and purge skipped_dry_run, derived proposal only
                O->>DB: ROLLBACK, no sync_runs row
            end
            O->>DB: INSERT audit_events sync_run.trigger with mode
            O->>L: release_sync_lock
            O-->>T: SyncRun, id present only when LIVE
        end
    end
```

### 11.9 D12 — Employee-sync business workflow (per employee record)

```mermaid
flowchart TD
    E["BambooHR employee record"] --> ST["normalize_employee_status:<br/>Active / Inactive / Terminated / Unknown"]
    ST --> LC{"resolve_employment_lifecycle_state"}
    LC -->|"Terminated"| DROP1["not persistence-eligible;<br/>handled by reconcile or purge if previously known"]
    LC -->|"status Active or other AND hire_date after as_of"| FUT["FUTURE_STARTER: persisted,<br/>excluded from leave and assignment eligibility"]
    LC -->|"Active AND hire_date on or before as_of"| ACT["ACTIVE: fully eligible"]
    LC -->|"Inactive or Unknown, not future"| DROP2["not persisted, never inserted"]
    FUT --> UP["Upsert employees on source_key;<br/>update not insert on re-run"]
    ACT --> UP
    UP --> RT["Resolve Reports-To to manager_name, manager_email, manager_number"]
    RT --> CA["Upsert employee_client_assignments;<br/>many-to-many, dedupe per client, CLOSED rows kept"]
    CA --> CM["Link client_managers junctions for the client"]
    CM --> LV["Upsert leave_balance_snapshots and leave_requests for the employee"]
    LV --> DERIVED{"DERIVED_ACCESS_SYNC_RECONCILE_ENABLED?"}
    DERIVED -->|"yes"| REC["reconcile_user derived grants:<br/>BP from manager_email, CM from junctions;<br/>soft-revoke stale, honour suppressions, quarantine on identity conflict"]
    DERIVED -->|"no"| ENDP["stage reports disabled"]
```

---

## 12. Authentication and security

### 12.1 Authentication model

- **Frontend:** `@azure/msal-browser` ^5, authorization-code flow with PKCE, SPA redirect. Tokens cached in `sessionStorage` (not `localStorage`). MSAL config from `NEXT_PUBLIC_*` build-time vars (`NEXT_PUBLIC_ENTRA_CLIENT_ID`, `NEXT_PUBLIC_ENTRA_AUTHORITY`, `NEXT_PUBLIC_API_SCOPE`, `NEXT_PUBLIC_REDIRECT_URI`). The web app acquires an access token for the API scope and sends it as `Authorization: Bearer` on every API call (`apps/web/lib/api.ts`).
- **Backend:** stateless bearer-token validation on every protected route — no server session, no cookie. `app/core/security.py::decode_and_validate_token`:
  - Fetches the tenant JWKS (cached, TTL 3600 s) and verifies the RS256 signature.
  - **`aud`** must be in the accepted-audience allow-list (`ENTRA_API_AUDIENCE` plus `ENTRA_ACCEPTED_AUDIENCES`, deduped).
  - **`iss`** must be in `ENTRA_ALLOWED_ISSUERS` (explicit allow-list; the v1 `sts.windows.net/<tid>/` and v2 `login.microsoftonline.com/<tid>/v2.0` issuers for this tenant).
  - **`scp`** must contain `ENTRA_REQUIRED_SCOPE` (default `access_as_user`) when configured.
  - `exp` / `nbf` enforced by `jose.jwt.decode`.
  - Every failure maps to a **stable `error_code`** (`missing_bearer_token`, `invalid_token`, `token_expired`, `invalid_audience`, `invalid_issuer`, `insufficient_scope`, `missing_object_id`, `missing_email_claim`) returned as `401` (403 for `insufficient_scope`).

### 12.2 Dev auth bypass (non-production only)

`app/core/dev_auth.py` — active **only** when `ENVIRONMENT == "dev"` (`is_dev_auth_available`). Sends `X-Dev-User-Email: <seeded user>`; `resolve_dev_user` looks up an existing seeded `users` row and **never creates one**. On every Azure-hosted environment (`azure-dev`, `uat`, `prod`) `ENVIRONMENT != "dev"`, so the bypass and all `/api/v1/dev/*` routes are inert (`404`). Confirmed live via `GET /api/v1/config` (`dev_auth_enabled=false` on Dev and UAT).

### 12.3 Authorization

See §9 — Entra authenticates, `compute_scope` authorizes, `require_portal_admin` / `require_no_active_view_as` gate the admin surface. Out-of-scope resource ids return `404`, never `403` (no existence oracle).

### 12.4 Transport & headers

- **HTTPS-only** on every App Service (HTTP→HTTPS redirect; `minTlsVersion` 1.2). Custom domains use App Service Managed Certificates (free, auto-renew) with SNI SSL (see §13, `docs/CUSTOM_DOMAIN_SETUP.md`).
- API responses default to `Cache-Control: no-store` (`app/main.py` middleware), except `/calendar/holidays` (`public, max-age=3600`) and the photo proxy (`private, max-age=86400`).
- Every request/response carries `X-Correlation-Id` (`CorrelationIdMiddleware`) for log correlation.
- CORS: `allow_origins` = `ALLOWED_ORIGINS` (comma-separated, exact origins — the deployed web origins per environment); credentials allowed; the middleware is outermost.
- Unhandled exceptions are caught by a guard middleware returning `500 {"detail":"Internal server error"}` — no stack trace, no internal detail to the client.

### 12.5 Secrets management

- All secrets live in **Azure Key Vault**, referenced from App Service settings as `@Microsoft.KeyVault(SecretUri=...)`. Nothing secret is committed. Key Vault access is via the App Service **system-assigned managed identity** (`DefaultAzureCredential`).
- Secret-bearing settings: `DATABASE_URL`, `BAMBOO_API_KEY`, `BAMBOO_COMPANY_DOMAIN`, Entra client secret (if any server-side flow), storage connection (where not MI).
- Blob Storage and Key Vault use **managed identity**, not connection strings, in Azure-hosted environments (`CONTENT_STORAGE_BACKEND=azure`).
- `/health/ready` explicitly **never** leaks the connection string on failure.

### 12.6 Data protection & privacy

- Employee PII (names, emails, phone, job data, leave) is imported from BambooHR and shown only within the caller's computed scope.
- The portal stores **no passwords** (identity is delegated to Entra) and **no payment data**.
- `sanitize_bamboo_error` strips URLs, keys and identifiers from any BambooHR error surfaced to a client or a `sync_runs` row.
- Audit events record actor + action + timestamp for every admin mutation and every impersonation.
- Screenshots in handover material use only authorised test identities with personal fields redacted (see §4 screenshot register).

### 12.7 Trust boundaries

| Boundary | Between | Controls |
|---|---|---|
| B1 Browser ↔ Web | End-user device ↔ Next.js app on App Service | HTTPS, MSAL PKCE, no secrets in client bundle beyond public `NEXT_PUBLIC_*`, `AuthGate` blocks unauthenticated render. |
| B2 Web ↔ API | Next.js ↔ FastAPI on App Service | HTTPS, bearer token per request, CORS exact-origin allow-list. |
| B3 API ↔ Entra | FastAPI ↔ Microsoft identity platform | JWKS over HTTPS, signature + `aud` + `iss` + `scp` allow-lists, JWKS cache TTL. |
| B4 API ↔ Azure SQL | FastAPI ↔ Serverless SQL | Private path via VNet integration + Private Endpoint, managed-identity or Key-Vault credential, least-privilege runtime login (no DDL), TLS. |
| B5 API ↔ Key Vault / Blob | FastAPI ↔ Key Vault / Storage | System-assigned managed identity, `DefaultAzureCredential`, RBAC data-plane roles only. |
| B6 API ↔ BambooHR | FastAPI ↔ BambooHR REST | Outbound HTTPS, API key from Key Vault, **read-only**, `sanitize_bamboo_error` on the return path. |
| B7 Admin ↔ Impersonated identity | Portal Admin ↔ View-As target scope | One-time SHA-256-hashed session key, 30-min TTL, one session per admin, mutation lock, full audit. |
| B8 External roles ↔ internal bench | `CLIENT_USER`/`CLIENT_MANAGER` ↔ `internal_bench`/`needs_review` clients | Hard skip in `compute_scope` — not observable at all. |

### 12.8 D7 — Authentication sequence (sign-in + first authorized call)

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant W as Web (Next.js and MSAL)
    participant E as Microsoft Entra ID
    participant API as FastAPI
    participant DB as Azure SQL
    U->>W: Open portal
    W->>W: AuthGate finds no account, redirects to sign-in
    W->>E: Authorization Code with PKCE, registered SPA redirect_uri
    U->>E: Authenticate, plus MFA or conditional access
    E-->>W: auth code
    W->>E: exchange code plus PKCE verifier
    E-->>W: access token (aud API) and id token, cached in sessionStorage
    W->>API: GET /api/v1/me with Bearer token
    API->>API: extract_bearer_token, else 401 missing_bearer_token
    API->>E: fetch JWKS, cached 3600s
    API->>API: verify RS256 sig and check aud, iss, scp, exp, nbf
    API->>API: resolve oid else 401, resolve email claim else 401
    API->>DB: get_or_provision_user oid, email, name
    alt first login
        API->>DB: INSERT users, convert newest PENDING or APPROVED preassignment (mode ADD), audit
    else returning
        API->>DB: refresh identity, if verified email changed then audit plus quarantine derived access
    end
    API->>DB: user.is_active? else 401 account_deactivated
    API->>DB: throttled derived-access reconcile if due
    API->>API: compute_scope(user)
    API-->>W: 200 MeOut with roles, client_relationships, is_portal_admin, counts
    W->>W: render shell, show Admin nav only if is_portal_admin
```

---

## 13. Infrastructure and environment topology

### 13.1 Platform

| Concern | Choice |
|---|---|
| Compute | Azure App Service (Linux). **API**: Python 3.13, Oryx zip build (`SCM_DO_BUILD_DURING_DEPLOYMENT=true` on the API), `gunicorn -k uvicorn.workers.UvicornWorker -w 2` via `startup.sh`. **Web**: Node, pre-built Next.js standalone (`output: "standalone"`), `SCM_DO_BUILD_DURING_DEPLOYMENT=false` (artifact deployed ready-to-run). |
| Database | Azure SQL, **Serverless** General Purpose (`GP_S_Gen5_*`), `autoPauseDelay=60` min. Dev is on the **free offer** (`useFreeLimit=true`, `freeLimitExhaustionBehavior=BillOverUsage`); UAT and Prod are ordinary paid serverless. Connection via `mssql+pyodbc`, ODBC Driver 18. |
| Object storage | Azure Blob Storage (`CONTENT_STORAGE_BACKEND=azure`) via managed identity / `DefaultAzureCredential` — announcement media & attachments. Local filesystem backend for local dev. |
| Secrets | Azure Key Vault, `@Microsoft.KeyVault(SecretUri=...)` references, App Service system-assigned managed identity. |
| Telemetry | Application Insights (per environment). |
| Networking | VNet integration on the API App Service; Private Endpoint / private DNS for Azure SQL; Storage and Key Vault reachable over the platform network with RBAC. |
| DNS / TLS | Cloudflare DNS (**DNS-only**, not proxied): `CNAME` to the App Service default hostname + `asuid.<host>` TXT for domain verification. App Service Managed Certificates (free, GeoTrust "TLS RSA CA G1"), SNI SSL, HTTPS-only. |
| IaC | Bicep — `infra/main.bicep` (subscription scope, creates the RG) → `infra/resources.bicep` → `infra/modules/*`. Parameter files `infra/main.uat.bicepparam`, `infra/main.prod.bicepparam`. No Owner/RBAC role assignments in the templates. |

### 13.2 Environments

| Property | Dev | UAT | Prod |
|---|---|---|---|
| `ENVIRONMENT` string | `azure-dev` | `uat` | `prod` |
| In `AZURE_HOSTED_ENVIRONMENTS` | yes | yes | yes |
| Dev-auth bypass | **off** (`!= "dev"`) | off | off |
| Deployed from | `develop` (CI green) | tag `uat-2026-08-30` (`8688fe9`) | tag `prod-2026-08-30` (`8688fe9`) |
| SQL | `GP_S_Gen5_2`, free offer | `GP_S_Gen5_1`, paid serverless | `GP_S_Gen5_1`, paid serverless |
| Alembic head | `e2f3a4b5c6d7` (normal upgrade) | `e2f3a4b5c6d7` (via stamped-drift + guarded catch-up DDL — see §7.5) | `e2f3a4b5c6d7` (guarded catch-up DDL; full DB copy taken first) |
| `DERIVED_ACCESS_READ_ENABLED` | `true` | unset → **false** | unset → **false** (ships dormant) |
| `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` | `true` | false | false |
| `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | `true` | false | false |
| `ENABLE_BAMBOO_SYNC_WRITES` | `true` | `true` | Unknown — requires verification (confirm on the Prod API before relying on it) |
| `BAMBOO_SYNC_SCHEDULER_ENABLED` | `true` | `true` | Unknown — requires verification |
| Custom domain | per `docs/CUSTOM_DOMAIN_SETUP.md` | per `docs/CUSTOM_DOMAIN_SETUP.md` | per `docs/CUSTOM_DOMAIN_SETUP.md` |
| App exposes git SHA at runtime | no | no | no (rely on `docs/ENVIRONMENT_RELEASES.md`) |

> Exact resource names, hostnames, subscription and resource-group identifiers are held in `infra/*.bicepparam`, `docs/CUSTOM_DOMAIN_SETUP.md` and `docs/ENVIRONMENT_RELEASES.md` and are **not reproduced here** (operational configuration, not architecture).

### 13.3 Configuration responsibility matrix

| Setting class | Owned/managed in | Applied by | Changed how |
|---|---|---|---|
| Resource topology (App Service, SQL, Storage, KV, App Insights, VNet) | `infra/*.bicep` + `*.bicepparam` | `az deployment sub create` | PR to `infra/`, redeploy |
| Secrets (`DATABASE_URL`, `BAMBOO_API_KEY`, …) | Azure Key Vault | KV reference in App Service settings | Rotate in KV; App Service picks up new version |
| Non-secret app settings (`ENVIRONMENT`, feature flags, `ALLOWED_ORIGINS`, `PUBLIC_HOLIDAY_ICS_URL`) | App Service application settings | `az webapp config appsettings set` | Ops change + API restart; record in `docs/ENVIRONMENT_RELEASES.md` |
| Frontend public config (`NEXT_PUBLIC_*`) | CI build env for the web app | inlined at `next build` | Rebuild + redeploy web |
| Entra app registration (redirect URIs, exposed scope, audiences) | Microsoft Entra portal | Entra admin | Entra change + update `ENTRA_*` allow-lists on API |
| DNS + TLS | Cloudflare DNS + App Service Managed Certs | Ops | per `docs/CUSTOM_DOMAIN_SETUP.md` |
| Schema | `database/migrations/versions/*` | out-of-band `alembic upgrade` (never on startup) | PR + migration + operator run per §7 |

### 13.4 D5 — Deployment topology

```mermaid
flowchart TB
    subgraph Client["Client"]
        BR["User browser + MSAL"]
    end
    subgraph Entra["Microsoft Entra ID"]
        IDP[("OAuth2 / OIDC + JWKS")]
    end
    subgraph CF["Cloudflare DNS (DNS only)"]
        DNS["CNAME + asuid TXT"]
    end
    subgraph AZ["Azure, per environment: dev / uat / prod"]
        subgraph ASP["App Service Plan (Linux)"]
            WEB["App Service: Web<br/>Next.js standalone, Node"]
            API["App Service: API<br/>Python 3.13, gunicorn + 2 uvicorn workers<br/>APScheduler cron 0/6/12/18 UTC"]
        end
        KV[("Key Vault<br/>Key Vault refs")]
        SQL[("Azure SQL Serverless<br/>GP_S_Gen5_x, auto-pause 60m")]
        BLOB[("Blob Storage<br/>announcement media")]
        AI[("Application Insights")]
        VNET["VNet integration + Private Endpoint"]
    end
    BAMBOO[("BambooHR REST API, read only")]
    BR -->|"HTTPS"| DNS
    DNS -->|"CNAME"| WEB
    BR -->|"HTTPS Bearer"| API
    BR -->|"redirect / token"| IDP
    API -->|"JWKS, validate aud/iss/scp"| IDP
    WEB -->|"SSR or proxy some calls"| API
    API --- VNET
    VNET --- SQL
    API -->|"managed identity"| KV
    API -->|"managed identity"| BLOB
    API -->|"telemetry"| AI
    WEB -->|"telemetry"| AI
    API -->|"outbound HTTPS, API key from Key Vault"| BAMBOO
```

---

## 14. Configuration reference

Values are **never** reproduced here. Names, purpose and source only. Backend settings are defined in `apps/api/app/core/config.py` (`Settings`, pydantic-settings); frontend in `apps/web/lib/config.ts`.

### 14.1 Backend environment variables (names only)

| Variable | Purpose | Secret? | Source in Azure |
|---|---|---|---|
| `ENVIRONMENT` | One of `dev` / `test` / `uat` / `prod` / `azure-dev`. Gates dev-auth, fail-closed validation. | no | App setting |
| `DATABASE_URL` | SQLAlchemy URL (`mssql+pyodbc://…` in Azure, `sqlite://` locally). | **yes** | Key Vault ref |
| `ALLOWED_ORIGINS` | Comma-separated exact CORS origins (deployed web origin(s)). | no | App setting |
| `ENTRA_TENANT_ID` | Tenant GUID for issuer/JWKS construction. | no | App setting |
| `ENTRA_API_AUDIENCE` | Primary accepted `aud`. | no | App setting |
| `ENTRA_ACCEPTED_AUDIENCES` | Extra accepted `aud` values (comma-separated). | no | App setting |
| `ENTRA_ALLOWED_ISSUERS` | Explicit `iss` allow-list (v1 + v2). | no | App setting |
| `ENTRA_REQUIRED_SCOPE` | Required `scp` value (default `access_as_user`). | no | App setting |
| `ENTRA_JWKS_URL` | Override JWKS endpoint (else derived from tenant). | no | App setting |
| `BAMBOO_COMPANY_DOMAIN` | BambooHR subdomain. | **yes** | Key Vault ref |
| `BAMBOO_API_KEY` | BambooHR API key (read-only). | **yes** | Key Vault ref |
| `BAMBOO_SYNC_INTERVAL_HOURS` | **Legacy / ignored** — schedule is a fixed cron. | no | App setting (remove) |
| `BAMBOO_SYNC_SCHEDULER_ENABLED` | Master switch for the in-process scheduler. | no | App setting |
| `ENABLE_BAMBOO_SYNC_WRITES` | Allow LIVE sync (persist). Off ⇒ scheduler downgrades to dry-run, manual LIVE is 403. | no | App setting |
| `SYNC_PHYSICAL_PURGE_ENABLED` | Allow the physical-delete stage (default true; also needs a non-null actor). | no | App setting |
| `DERIVED_ACCESS_READ_ENABLED` | `compute_scope` honours derived BP/CM grants. | no | App setting |
| `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` | Reconcile a user's derived access on login; also gates admin `reconcile dry_run=false`. | no | App setting |
| `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | Run the derived-access reconcile stage inside sync. | no | App setting |
| `CONTENT_STORAGE_BACKEND` | `azure` (Blob, managed identity) or `local`. | no | App setting |
| `AZURE_STORAGE_ACCOUNT` / container settings | Blob target for announcement media. | no (MI auth) | App setting |
| `PUBLIC_HOLIDAY_ICS_URL` | ICS feed for `/calendar/holidays` (default Sri Lanka officeholidays). | no | App setting |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | App Insights telemetry. | **yes** | Key Vault ref / App setting |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | API build behaviour (Oryx). Web app sets it `false`. | no | App setting |
| `WEBSITES_PORT` / `PORT` | Container port for gunicorn. | no | App setting |

> If a variable above is not present in an environment, `config.py` applies its default; `validate_for_environment` **fails closed** (startup error) when a required production setting is missing or unsafe (e.g. dev-auth in a non-dev environment, missing Entra audience, sqlite in Azure).

### 14.2 Frontend build variables (names only — inlined at `next build`)

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Base URL of the API for this environment. |
| `NEXT_PUBLIC_ENTRA_CLIENT_ID` | SPA app registration client ID. |
| `NEXT_PUBLIC_ENTRA_AUTHORITY` | `https://login.microsoftonline.com/<tenant>`. |
| `NEXT_PUBLIC_API_SCOPE` | Scope requested for the API access token (`api://…/access_as_user`). |
| `NEXT_PUBLIC_REDIRECT_URI` | Registered SPA redirect URI for this environment. |
| `NEXT_PUBLIC_POST_LOGOUT_REDIRECT_URI` | Post-logout landing URI. |
| `NEXT_PUBLIC_ENVIRONMENT` | Display/telemetry label. |

### 14.3 Non-obvious configuration rules

- `entra_accepted_audiences_list` = `ENTRA_API_AUDIENCE` + `ENTRA_ACCEPTED_AUDIENCES`, deduplicated — a token whose `aud` is either the `api://<id>` URI **or** the bare client-id GUID validates.
- `allowed_origins_list` is a plain comma split — no wildcards, no trailing-slash tolerance; the value must be the exact scheme+host(+port).
- `AZURE_HOSTED_ENVIRONMENTS = {azure-dev, uat, prod}` — used to require Key Vault / managed identity and forbid sqlite.
- `get_settings()` is `@lru_cache`d — an App Service setting change needs an **API restart** to take effect.

---

## 15. CI/CD and release management

### 15.1 CI (`.github/workflows/ci.yml`) — runs on every PR and push

| Job | Steps |
|---|---|
| **backend** | `pip install` (`apps/api/requirements.txt` + dev); **`ruff check`**; **`pytest`** (full suite, SQLite); **Alembic single-head check** — `alembic heads` must report exactly one `(head)`. |
| **frontend** | `npm ci` (`apps/web`); **`tsc --noEmit`**; **`eslint`**; **`vitest run`**; **`next build`** (Turbopack, standalone) to catch build/type breaks. |

There is **no CD**. CI is a gate, not a deployer.

### 15.2 Deployment (manual, per environment)

Frontend (`apps/web`) and backend (`apps/api`) are deployed with `az webapp deploy` from a built artifact — steps recorded in the auto-memory *Frontend deploy recipe* and `docs/ENVIRONMENT_RELEASES.md`:

- **Web:** `next build` with the environment's `NEXT_PUBLIC_*`, zip `.next/standalone` (+ `.next/static`, `public`), deploy with `SCM_DO_BUILD_DURING_DEPLOYMENT=false`.
- **API:** zip `apps/api`, deploy with Oryx build (`SCM_DO_BUILD_DURING_DEPLOYMENT=true`), `startup.sh` runs `gunicorn`.
- **Migrations:** applied separately and beforehand by an operator (§7.3) — never by the deploy step.

### 15.3 Branch & release model

- `main` — protected, release-ready. `develop` — integration. `feature/*`, `fix/*`, `docs/*`, `infra/*` — topic branches, PR into `develop`.
- Releases are annotated tags on the promoted commit: `dev-2026-08-30`, `uat-2026-08-30`, `prod-2026-08-30` (all `8688fe9` for the 2026-08 release).
- **PRs are merged by the repository owner via the GitHub UI**, not by automation and not self-merged.
- `docs/ENVIRONMENT_RELEASES.md` is the authoritative record of what commit/tag is in each environment and any out-of-band schema work performed.

### 15.4 Promotion path

`develop` (Dev, continuous) → cut tag → UAT → validate (§16) → cut tag → Production. The **same commit** is promoted through all three; only configuration differs (§13.2).

### 15.5 D13 — CI/CD & promotion flow

```mermaid
flowchart TD
    DEVR["feature/* fix/* docs/*"] -->|"PR"| CID{"CI: ruff, pytest, alembic single-head,<br/>tsc, eslint, vitest, next build"}
    CID -->|"red"| DEVR
    CID -->|"green, owner merges"| DEVELOP["develop branch"]
    DEVELOP -->|"manual az webapp deploy<br/>plus operator alembic upgrade"| DEVENV[("Dev App Service + SQL")]
    DEVELOP -->|"owner cuts tag uat-YYYY-MM-DD"| UATTAG["tag"]
    UATTAG -->|"manual deploy +<br/>verified schema catch-up"| UATENV[("UAT App Service + SQL")]
    UATENV -->|"release-test matrix passes"| GATE{"Promote to Prod?"}
    GATE -->|"yes, full DB copy first"| PRODTAG["tag prod-YYYY-MM-DD"]
    PRODTAG -->|"manual deploy +<br/>guarded catch-up DDL"| PRODENV[("Prod App Service + SQL")]
    PRODENV --> REC["Update docs/ENVIRONMENT_RELEASES.md"]
```

### 15.6 Generated handover copies (PDF / HTML)

- **Source of truth:** this Markdown file, `docs/TECHNICAL_HANDOVER.md`, versioned in Git.
- **Generated copies** (not required to be committed; established policy is that binary handover copies may live outside Git):
  - `Customer_Portal_V2_Technical_Handover.html` — self-contained, single file, Mermaid rendered client-side via the pinned CDN bundle; primary rendered artifact.
  - `Customer_Portal_V2_Technical_Handover.pdf` — A4 print export produced from that HTML (headless Chromium `page.pdf()`), headers/footers with page numbers; secondary artifact.
- **Regeneration:** render the Markdown to HTML with a Mermaid-aware converter, open it headless, wait for every `mermaid` block to finish rendering, then export to PDF (A4, `printBackground`, 12–15 mm margins). Inspect the PDF page-by-page before distributing. The helper scripts used for this live in the session scratchpad and are intentionally **not** committed (they pull a CDN bundle and are environment-specific); the procedure above is the contract.
- The generated copies carry **no** content that is not in this Markdown file.

---

## 16. Testing and quality assurance

### 16.1 Backend test suite (`apps/api`, `pytest`)

Runs against SQLite in CI. Notable areas (directory `apps/api/tests/`):

| Area | Representative files |
|---|---|
| Auth / token validation | `tests/test_security.py`, `test_get_current_user.py` |
| Authorization matrix (role × capability) | `tests/authorization/test_matrix.py`, `test_leave_and_dashboard.py`, `test_calendar.py`, `test_prospective_scope.py`, `test_derived_access_scope.py`, `test_client_manager_bamboo_derived_scope.py`, `test_future_starter_visibility.py`, `test_client_classification.py`, `test_multi_client_and_bench.py`, `test_relationship_source.py` |
| Provisioning / identity | `test_portal_admin_bootstrap.py`, `test_derived_access_reconcile.py` |
| Sync | `tests/integration/test_sync.py` (incl. "repeated sync does not duplicate records"), `test_assignment_deduplication.py`, `test_future_starters.py`, `test_active_only_employee_insertion.py`, `test_client_managers_sync.py`, `integration/test_derived_access*.py` |
| Domain services | `test_employee_status.py`, `test_employment_lifecycle.py`, `test_calendar_holidays.py`, `test_bamboo_upsert_rules.py` |
| Repos / reads | `test_employee_client_assignments_repo.py`, `test_leave_team_endpoints.py`, `test_manager_employee_number_and_leave_parity.py`, `test_me_client_scope_kind.py` |
| Migrations | Alembic single-head check in CI; migration round-trip tests where present. |

Run locally: `cd apps/api && ruff check . && pytest && alembic heads`.

### 16.2 Frontend checks (`apps/web`)

`npm run lint` (eslint), `npx tsc --noEmit`, `npm run test` (vitest), `npm run build` (next build). Component tests around the dashboard carousel, `AuthGate`, nav gating, and API client.

### 16.3 Release-test matrix (executed at UAT before each promotion)

| # | Check | Expected |
|---|---|---|
| 1 | Sign in as a standard client user (Entra) | Lands on Dashboard; Admin nav hidden |
| 2 | `GET /api/v1/me` | Correct `client_relationships`, counts, `is_portal_admin=false` |
| 3 | Assigned Team list | Only in-scope employees; multi-client employee appears once per visible client |
| 4 | Employee detail + photo + leave | In scope 200; out-of-scope id 404 |
| 5 | Team leave / recent requests (90-day + full history) | Correct rows, `duration_days` inclusive |
| 6 | Calendar holidays | Same list for every role; `Cache-Control: public` |
| 7 | Sign in as Portal Admin | Admin nav visible; all `/admin/*` reads 200 |
| 8 | Non-admin hits `/api/v1/admin/users` | 403 |
| 9 | View-As a provisioned client user | Admin sees target's scope; mutating admin routes 403; End restores |
| 10 | View-As a prospective (not-signed-in) email with a real Reports-To line | Preview scope shown; nothing written to `users`/grants |
| 11 | Trigger sync — dry run | Success, no `sync_runs` row, one `sync_run.trigger` audit (mode DRY_RUN) |
| 12 | Trigger sync — LIVE (if `ENABLE_BAMBOO_SYNC_WRITES`) | `sync_runs` row with `id`; re-run creates no duplicates |
| 13 | Concurrent sync trigger | Second request 409 |
| 14 | Announcement CRUD + carousel | Hero/News render; 0/1/many safe; sanitised HTML |
| 15 | Health endpoints | `/health/live` ok; `/health/ready` ok; ready never leaks the connection string |
| 16 | First authenticated request after a schema change | 200/401 — **not** 500 `Invalid column name …` (§7.5 regression guard) |
| 17 | Derived-access posture | Matches the intended per-env flag state (§13.2) |

### 16.4 Manual QA references

`docs/UI_PARITY.md`, `docs/CALENDAR_PARITY.md`, `docs/DASHBOARD_VISIBILITY_MATRIX.md`, `docs/USER_MANUAL.md` (operator walk-through).

---

## 17. Observability and support

### 17.1 Signals

| Signal | Where | Notes |
|---|---|---|
| Structured logs | App Service log stream / App Insights traces | `logging.basicConfig(level=INFO)`; every line correlatable by `X-Correlation-Id`. |
| Request telemetry | Application Insights (per env) | Latency, failures, dependency calls (SQL, BambooHR, Entra JWKS). |
| Health | `GET /health/live` → `{"status":"ok"}`; `GET /health/ready` → SELECT 1 (503 if DB unreachable; **never** leaks the connection string). | Use `ready` for load-balancer / uptime checks. |
| Runtime config echo | `GET /api/v1/config` → `{environment, dev_auth_enabled, derived_access_read_enabled, derived_access_login_reconcile_enabled, derived_access_sync_reconcile_enabled}` | Fast way to confirm an environment's feature-flag posture. No secrets. |
| Sync history | `GET /api/v1/admin/sync-runs` + `audit_events` timeline | `FAILED` rows carry the sanitised error + partial `step_results`. |
| Audit timeline | `audit_events` (admin UI, read-only) | Every admin mutation, View-As start/end/expiry, identity events, sync triggers, Data Explorer views. |
| No runtime build marker | — | The app does **not** expose its git SHA; confirm deployed commit via `docs/ENVIRONMENT_RELEASES.md`. |

### 17.2 Troubleshooting table

| Symptom | Likely cause | First checks / action |
|---|---|---|
| All authenticated calls 500, `Invalid column name '<x>'` in logs | Schema drift — `alembic_version` stamped past un-applied DDL (§7.5) | Compare `sys.columns` against Dev; apply guarded catch-up DDL mirroring the missing migration; restart API |
| `/health/ready` 503, `/health/live` ok | Azure SQL paused (serverless idle) or unreachable | Wake with any query; check Private Endpoint / VNet; check SQL not paused for the free-tier cap (Dev only) |
| 401 `invalid_audience` / `invalid_issuer` for everyone | Entra app registration changed, or `ENTRA_*` allow-lists stale | Reconcile `ENTRA_API_AUDIENCE` / `ENTRA_ACCEPTED_AUDIENCES` / `ENTRA_ALLOWED_ISSUERS` with the app registration; restart API |
| 401 `account_deactivated` for a valid user | `users.is_active=false` (admin deactivated) | Re-activate via `/admin/users/{id}/activate` |
| Sign-in loops / redirect error | SPA redirect URI mismatch, or `NEXT_PUBLIC_*` wrong for the env | Verify registered redirect URI == `NEXT_PUBLIC_REDIRECT_URI`; rebuild web if a `NEXT_PUBLIC_*` changed |
| CORS error in browser console | `ALLOWED_ORIGINS` missing the exact web origin | Add exact scheme+host to `ALLOWED_ORIGINS`; restart API |
| Sync trigger returns 409 forever | Stale lock from a crashed run | `sync_locks` row auto-reclaims after 30 min; if stuck longer, inspect the row / last `sync_runs` |
| Manual LIVE sync returns 403 | `ENABLE_BAMBOO_SYNC_WRITES` not true on that server | Intended safety; set the flag + restart only if LIVE writes are desired |
| Derived BP/CM access not taking effect | `DERIVED_ACCESS_READ_ENABLED` false, or user quarantined | Check `GET /api/v1/config`; check `users.derived_access_quarantined_at`; run admin reconcile dry-run |
| Employee missing from a manager's team | Team-scoped manager with no `manager_employee_assignments` / junction match; or employee is a future starter | Add explicit team rows; confirm `employment_lifecycle_state` |
| Announcement image not loading | `CONTENT_STORAGE_BACKEND` / storage MI role | Verify managed-identity data-plane role on the storage account |
| Duplicate-email user can't see expected access | Both users quarantined on `identity.duplicate_email_detected` | Resolve the duplicate in Entra; clear quarantine via reconcile |

### 17.3 Support workflow

1. Get the `X-Correlation-Id` from the user / response.
2. Filter App Insights traces by that id → find the failing dependency or the raised error.
3. Check `GET /api/v1/config` for the environment's flag posture; check `/health/ready`.
4. For access questions, reproduce with **View-As** (provisioned) or a **prospective** preview — never by editing the user's grants blindly.
5. For data questions, use the **Data Explorer** (read-only, audited) or `GET /admin/sync-runs`.
6. Escalate schema/infra issues to the owner with the correlation id, the exact error, and the environment's `docs/ENVIRONMENT_RELEASES.md` line.

---

## 18. Backup, recovery and rollback

### 18.1 What is backed up

| Asset | Mechanism | Notes |
|---|---|---|
| Azure SQL (all envs) | Azure SQL automated backups — point-in-time restore (PITR) within the service's retention window; optional LTR if configured | The authoritative store. Restore creates a **new** database; repoint `DATABASE_URL` after a restore. |
| Pre-change DB copy | Manual `CREATE DATABASE … AS COPY OF …` (or export) taken **before any Production schema change** (§7.5) | Established practice for the 2026-08 release. |
| Blob Storage (announcement media) | Storage account redundancy (LRS/GRS as provisioned); optional soft-delete/versioning | Loss impact is limited to announcement images/attachments. |
| Key Vault | Soft-delete + purge protection (as provisioned) | Secret recovery within retention. |
| Code & IaC | Git (GitHub private origin) + tags | `main`/`develop` + release tags; `infra/*.bicep` reproduces resources. |
| Schema definition | `database/migrations/versions/*` in Git | Head `e2f3a4b5c6d7`. |
| Environment state record | `docs/ENVIRONMENT_RELEASES.md` | What commit/tag + out-of-band DDL is in each env. |

> Exact retention days, redundancy tier and LTR policy are **operational configuration** — confirm in the Azure portal / `infra` params. Where not verifiable from the repo: *Unknown — requires verification.*

### 18.2 Recovery scenarios

| Scenario | Recovery |
|---|---|
| Bad application deploy | Redeploy the previous artifact / previous tag with `az webapp deploy`. Frontend and backend are independent — roll back only the broken side. No DB change needed if no migration ran. |
| Bad migration / schema drift | **Do not blind-`alembic downgrade`.** Restore from the pre-change DB copy or PITR to a new database, verify, repoint `DATABASE_URL`, restart API. Then fix the migration and re-apply with guarded DDL (§7.5). |
| Corrupt / unwanted data change from a LIVE sync | LIVE sync is idempotent upserts + guarded reconcile (>50 % deactivation aborts); a genuine bad outcome is recovered by PITR to just before the run. Investigate the `sync_runs` row + `audit_events`. |
| Accidental announcement deletion | Restore the row via PITR to a copy and re-enter, or re-upload media. |
| Lost secret | Recover from Key Vault soft-delete; otherwise rotate at the source (BambooHR key, DB credential) and update the KV secret. |
| Region / resource loss | Re-provision from `infra/*.bicep` + `*.bicepparam`; restore SQL from backup/geo-restore; redeploy artifacts; re-point DNS. |

### 18.3 Rollback constraints

- Migration downgrades are **limited** (§7.4): `e2f3a4b5c6d7` refuses to downgrade with a PROSPECTIVE View-As row present; several downgrades depend on `mssql_drop_default`; downgrades that drop populated columns/tables are unsafe on Production.
- App Service deployment slots are **not** in use for these environments — rollback is "redeploy the prior artifact", not a slot swap. *(Unknown — requires verification if slots are later added.)*
- There is **no automated rollback** — every rollback is a deliberate operator action recorded in `docs/ENVIRONMENT_RELEASES.md`.

### 18.4 D15 — Incident / rollback decision flow

```mermaid
flowchart TD
    INC["Incident detected:<br/>5xx spike, auth broken, or wrong data"] --> ID["Get X-Correlation-Id;<br/>check App Insights, /health/ready, /api/v1/config"]
    ID --> Q1{"Started right after a deploy?"}
    Q1 -->|"yes, code only, no migration"| RB1["Redeploy previous artifact or tag,<br/>broken side only"]
    Q1 -->|"yes, a migration or DDL ran"| Q2{"Schema drift?<br/>Invalid column or missing table"}
    Q2 -->|"yes"| RB2["Apply guarded catch-up DDL from Dev shape,<br/>or restore pre-change copy or PITR then repoint DATABASE_URL"]
    Q2 -->|"no"| Q3{"Data damaged by a LIVE sync?"}
    Q1 -->|"no"| Q4{"External dependency?<br/>Entra, BambooHR, or SQL paused"}
    Q3 -->|"yes"| RB3["PITR to just before the sync run;<br/>verify sync_runs and audit_events"]
    Q3 -->|"no"| Q4
    Q4 -->|"Entra aud or iss"| RB4["Reconcile ENTRA allow-lists with app registration; restart API"]
    Q4 -->|"SQL paused or unreachable"| RB5["Wake DB; check VNet and Private Endpoint;<br/>check free-tier cap on Dev"]
    Q4 -->|"BambooHR"| RB6["No user-facing impact if reads only;<br/>sync retries on next cron; check sanitized error"]
    Q4 -->|"none of these"| ESC["Escalate to owner with correlation id,<br/>exact error, ENVIRONMENT_RELEASES.md line"]
    RB1 --> VER
    RB2 --> VER
    RB3 --> VER
    RB4 --> VER
    RB5 --> VER
    RB6 --> VER
    VER["Verify: sign-in works, /health/ready ok,<br/>first authed request is 200 or 401 not 500"] --> DOC["Record action and outcome in docs/ENVIRONMENT_RELEASES.md"]
```

---

## 19. Developer onboarding

### 19.1 Prerequisites

- Python 3.13, Node 20+ (matching `apps/web/package.json` engines), Git.
- ODBC Driver 18 for SQL Server (only needed to talk to Azure SQL; local dev uses SQLite).
- An Entra account in the tenant for real-auth testing (optional — dev-auth works without one locally).

### 19.2 First-run (local, SQLite, dev-auth)

```bash
git clone <private-origin> customer-portal-v2 && cd customer-portal-v2

# --- API ---
cd apps/api
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt   # or: pip install -e ".[dev]"
cp .env.example .env         # set ENVIRONMENT=dev, DATABASE_URL=sqlite:///./dev.db
alembic upgrade head         # create the schema
python -m app.seed           # seed baseline users/clients (dev only) — see app/seed.py
uvicorn app.main:app --reload --port 8000

# --- Web (new terminal) ---
cd apps/web
npm ci
cp .env.example .env.local   # set NEXT_PUBLIC_API_BASE_URL=http://localhost:8000, NEXT_PUBLIC_ENVIRONMENT=dev
npm run dev                   # http://localhost:3000
```

With `ENVIRONMENT=dev`, authenticate by sending `X-Dev-User-Email: <seeded user email>` (the web dev tooling sets this automatically in dev). No Entra needed.

### 19.3 Everyday commands

| Task | Command |
|---|---|
| Backend lint + tests + head check | `cd apps/api && ruff check . && pytest && alembic heads` |
| New migration | `cd apps/api && alembic revision --autogenerate -m "..."` then hand-edit for cross-dialect safety (§7.1) and test `upgrade` + `downgrade` on SQLite |
| Frontend checks | `cd apps/web && npm run lint && npx tsc --noEmit && npm run test && npm run build` |
| Run one test | `pytest apps/api/tests/authorization/test_matrix.py -k case_5 -q` |
| Inspect scope logic | `apps/api/app/services/scope.py` + `tests/authorization/` |

### 19.4 Making a change safely

1. Branch from `develop` (`feature/*` / `fix/*` / `docs/*`).
2. Code + tests. If a model changes, add a migration and run it both ways locally.
3. `ruff` + `pytest` + `alembic heads` (==1) + frontend checks all green.
4. PR into `develop`. CI must pass. The **owner merges** via GitHub.
5. Deploy is manual per §15.2; migrations are applied out-of-band per §7.3 by an operator.
6. Update `docs/ENVIRONMENT_RELEASES.md` when an environment moves.

### 19.5 Key files to read first

`apps/api/app/main.py` → `app/api/deps.py` → `app/services/scope.py` → `app/services/provisioning.py` → `app/services/derived_access.py` → `app/services/sync/orchestrator.py`; then `apps/web/lib/api.ts`, `apps/web/components/shell/`, `apps/web/components/AdminView.tsx`. Then this document's §8 and §9.

---

## 20. Maintenance and extension guidance

### 20.1 Adding an API endpoint

Add the route to the right `app/api/v1/*.py` router; depend on `get_scope` (and `require_portal_admin` / `require_no_active_view_as` for admin/mutating). **Never compute scope in the handler** — filter queries by the `Scope` object. Add request/response Pydantic models. Add an authorization test in `tests/authorization/` covering each role. Register the router in `app/main.py` under `/api/v1` if new.

### 20.2 Adding a role / relationship type

Prefer a **relationship**, not a new boolean. Extend `assignment.py` constants + `compute_scope`; decide the internal-bench interaction; add to the access matrix (§9.4) and the tests. If it is derived from BambooHR, model it as a `derived_access_grants` `kind` with a `source_key` scheme and wire it into `derived_access.py` reconciliation and `_apply_derived_grants` (flag-gated).

### 20.3 Adding a sync stage

Add to `app/services/sync/stages.py`; insert into the **fixed order** in `orchestrator.py::run_full_sync` deliberately (dependencies matter). Honour DRY_RUN (`skipped_dry_run` / read-only proposal) and the LIVE guards (roster-deactivation cap, actor required for deletes). Idempotent upsert on a `source_key`. Add an integration test in `tests/integration/`.

### 20.4 Adding a migration

Follow §7.1 rules: `op.batch_alter_table`, no `IS <literal>`, `sa.true()/false()`, a `downgrade` that raises if unsafe. Keep a **single head** (CI enforces). Test both directions on SQLite. Document any dialect-sensitive behaviour in the migration docstring. Never run it on app startup.

### 20.5 Changing a feature flag

All flags are App Service settings read through `@lru_cache get_settings()` — **restart the API** after changing one. Record the change and the reason in `docs/ENVIRONMENT_RELEASES.md`. The derived-access trio (`READ` / `LOGIN_RECONCILE` / `SYNC_RECONCILE`) should be moved together when promoting the feature.

### 20.6 Frontend changes

`NEXT_PUBLIC_*` are build-time — a change needs a rebuild+redeploy of the web app, per environment. Keep the Admin nav gate (`me.is_portal_admin`) but never rely on it for security. New screens go under `apps/web/app/`; shared shell in `components/shell/`.

### 20.7 Dependencies

Backend deps in `apps/api/pyproject.toml` / `requirements*.txt`; frontend in `apps/web/package.json`. Bump behind CI. Watch `@azure/msal-browser` (auth), `python-jose` (token validation), `SQLAlchemy`, `alembic`, `APScheduler`, `pyodbc`.

---

## 21. Known limitations and technical debt

| Item | Detail | Impact |
|---|---|---|
| No runtime build marker | Neither app exposes its git SHA (`/health/*` + `/api/v1/config` only). | "What is deployed where" relies entirely on `docs/ENVIRONMENT_RELEASES.md`. **Recommended:** add `GIT_SHA` to `/api/v1/config`. |
| Schema drift risk on promotion | `alembic_version` can be stamped past un-applied DDL (§7.5 — hit on UAT and Prod in 2026-08). | Must verify actual schema objects before promoting; guarded catch-up DDL used as the fix. |
| Un-committed catch-up SQL | The UAT/Prod catch-up `.sql` scripts live in a session scratchpad, referenced from `docs/ENVIRONMENT_RELEASES.md`, **not in the repo**. | Column/index/constraint **names** on the catch-up tables may differ cosmetically from Alembic's Dev output. **Recommended:** column-level parity check UAT/Prod vs Dev; commit the scripts. |
| `docs/AUTHORIZATION_MATRIX.md` is stale | References the removed `employee_bp_assignments` / `EmployeeBPAssignment` / "Diji BP". | Use §9 of this document instead; refresh or delete that file. |
| Derived access dormant on UAT/Prod | `DERIVED_ACCESS_*` flags are off outside Dev by design. | The feature is unexercised in UAT/Prod until the flags are turned on; posture decision is outstanding. |
| No CD / no deployment slots | All deploys and rollbacks are manual artifact operations. | Slower recovery; more room for operator error. Mitigated by the release-test matrix + `ENVIRONMENT_RELEASES.md`. |
| Scheduler runs per gunicorn worker | 2 workers ⇒ 2 schedulers; `sync_locks` (30-min stale reclaim) is the only mutual exclusion. | Correct today; fragile if worker count grows a lot or a worker wedges mid-run for >30 min. |
| `BAMBOO_SYNC_INTERVAL_HOURS` ignored | Legacy setting still present on Dev; schedule is a fixed cron. | Cosmetic; remove the setting. |
| Legacy calendar SAS secret (historical) | The legacy portal proxied the holiday ICS via a URL with a hardcoded SAS token. V2 fetches the feed server-side with no secret. | Resolved in V2; noted for anyone comparing to the old system (`docs/CALENDAR_PARITY.md`). |
| `ENABLE_BAMBOO_SYNC_WRITES` / scheduler flag on Prod | Not verified from the repo at authoring time. | *Unknown — requires verification* on the Prod API before relying on scheduled LIVE sync in Production. |
| Single Portal Admin as scheduled-sync actor | `_resolve_scheduled_actor` returns the sole Portal Admin or `None`; with `None` the physical-purge stage is skipped. | If there are 0 or >1 Portal Admins, scheduled purge behaviour changes silently. |

---

## 22. Ownership and handover checklist

### 22.1 Ownership (to be completed by the receiving organisation)

| Area | Owner | Backup | Notes |
|---|---|---|---|
| Product / backlog | *Unknown — requires assignment* | | |
| Application code (frontend + backend) | *Unknown — requires assignment* | | Repo: private GitHub origin, `main`/`develop` |
| Azure subscription / infra / Bicep | *Unknown — requires assignment* | | `infra/*.bicep`, `*.bicepparam` |
| Database administration / migrations | *Unknown — requires assignment* | | Out-of-band `alembic upgrade`; break-glass credential holder |
| Entra app registrations | *Unknown — requires assignment* | | Redirect URIs, exposed scope, audiences |
| DNS / Cloudflare | *Unknown — requires assignment* | | `docs/CUSTOM_DOMAIN_SETUP.md` |
| BambooHR integration / API key | *Unknown — requires assignment* | | Read-only key in Key Vault |
| Support / on-call | *Unknown — requires assignment* | | Correlation-id workflow, §17 |
| Release management / approvals | *Unknown — requires assignment* | | Owner merges PRs; cuts tags; approves promotions |

### 22.2 Handover checklist

- [ ] Receiving team has access to the GitHub repo, Azure subscription, Entra tenant admin, Cloudflare zone, BambooHR admin, App Insights.
- [ ] Break-glass SQL admin credential transferred securely; runtime least-privilege login confirmed (no DDL).
- [ ] Key Vault access (managed identity + any operator break-glass) confirmed for each environment.
- [ ] `docs/ENVIRONMENT_RELEASES.md` reviewed; current commit/tag per environment confirmed against reality.
- [ ] UAT/Prod column-level schema parity vs Dev checked (or scheduled) — §21.
- [ ] Derived-access posture for UAT/Prod decided and recorded — §13.2 / §21.
- [ ] Prod `ENABLE_BAMBOO_SYNC_WRITES` / `BAMBOO_SYNC_SCHEDULER_ENABLED` verified — §13.2.
- [ ] `docs/AUTHORIZATION_MATRIX.md` refreshed or deleted in favour of §9 — §21.
- [ ] Backup retention / LTR / storage redundancy / soft-delete settings verified — §18.1.
- [ ] Release-test matrix (§16.3) run green against UAT.
- [ ] On-call runbook (§17.2 / §18.4) walked through with the support team.
- [ ] Ownership table (§22.1) completed with real names.
- [ ] Open doc PRs merged: `docs/user-manual` (PR #3), `docs/release-handover`, `docs/end-to-end-technical-handover`.

---

## 23. Appendices

### 23.1 Glossary

| Term | Meaning |
|---|---|
| Scope | The `Scope` dataclass from `compute_scope` — the set of clients/employees a caller may see, plus `is_portal_admin`. The single authorization primitive. |
| Portal Admin | `users.is_portal_admin = true`. The only global role. |
| Client User / Client Manager / Diji CS | Relationship types in `user_client_assignments`. |
| Client-wide / Team-scoped | `manager_scope` on a Client Manager assignment — whole client vs an explicit/junction employee list. |
| Business Partner (BP) | Derived: a user whose verified email == `employees.manager_email` (BambooHR "Reports To"). Employee-level visibility only. Materialised as a `derived_access_grants` row (`kind=BUSINESS_PARTNER`). |
| Derived Client Manager | Derived from the BambooHR client-manager junctions; always `TEAM_SCOPED`. `derived_access_grants` (`kind=CLIENT_MANAGER`). |
| Derived access | The BP/CM grants materialised by `derived_access.py` reconciliation; read only when `DERIVED_ACCESS_READ_ENABLED` and the user is not quarantined. |
| Suppression | `derived_access_suppressions` row — permanently blocks a specific derived grant from being re-created. |
| Quarantine | `users.derived_access_quarantined_at` set — all derived access ignored until a clean reconcile. Triggered by identity conflicts (email change, duplicate email, binding mismatch). |
| Pre-assignment | `portal_preassignments` row — an admin's intent (role, optional client hint, or PORTAL_ADMIN) converted **once** on the target's first login. `mode=ADD` only. |
| Provisioned user | A `users` row exists (created on first Entra login). |
| Prospective identity | No `users` row, but a supported source relationship resolves; previewable via a PROSPECTIVE View-As session. |
| View-As | Portal-Admin impersonation. `view_as_sessions`, one-time SHA-256-hashed key in `X-View-As-Session`, 30-min TTL, mutations blocked while active. |
| PROVISIONED / PROSPECTIVE (View-As) | Impersonating a real user vs previewing a not-yet-signed-in identity's computed scope. |
| Internal bench | `clients.classification ∈ {internal_bench, needs_review}` — hard-hidden from external roles in `compute_scope`. |
| Future starter | `employment_lifecycle_state = FUTURE_STARTER` — persisted, excluded from leave/assignment eligibility; `hire_date` strictly after the sync `as_of`. |
| DRY_RUN / LIVE | Sync modes — rollback + no `sync_runs` row vs commit + persisted run. |
| `source_key` | Stable natural key used for idempotent upserts throughout sync. |
| Correlation id | `X-Correlation-Id` request/response header for log correlation. |
| Guarded catch-up DDL | Existence-checked (`IF … IS NULL`), transactional T-SQL mirroring a migration's `upgrade()` body, used to fix schema drift (§7.5). |

### 23.2 Repository map

| Path | Contents |
|---|---|
| `apps/api/app/main.py` | FastAPI app, middleware order, lifespan (scheduler), health, router registration |
| `apps/api/app/core/` | `config.py` (Settings), `security.py` (token validation), `db.py` (engine + retry), `middleware.py`, `dev_auth.py` |
| `apps/api/app/api/deps.py` | `get_current_user`, View-As deps, `get_scope`, `require_portal_admin`, `require_no_active_view_as` |
| `apps/api/app/api/v1/` | Routers: `me`, `staff`, `dashboard`, `leave`, `calendar`, `public_config`, `dev`, `admin`, `data_explorer` |
| `apps/api/app/models/` | 18 SQLAlchemy models |
| `apps/api/app/services/` | `scope.py`, `provisioning.py`, `derived_access.py`, `scheduler.py`, `employment_lifecycle.py`, `employee_status.py`, `client_classification.py`, `view_as_security.py`, `calendar_holidays.py`, `content_storage.py`, `sync/` |
| `apps/api/app/services/sync/` | `orchestrator.py`, `stages.py`, `lock.py` |
| `apps/api/app/integrations/bamboo/` | `source.py`, `client.py`, `mappers.py`, `upsert_rules.py` |
| `apps/api/app/repositories/` | Query layer (all scope-filtered) |
| `database/migrations/versions/` | 20 Alembic migrations, head `e2f3a4b5c6d7` |
| `apps/web/app/` | Next.js App Router pages (`page`, `admin`, `staff`, `leave`, `calendar`, `not-found`, `layout`) |
| `apps/web/components/` | `shell/`, `AuthGate.tsx`, `DashboardView.tsx`, `AdminView.tsx`, … |
| `apps/web/lib/` | `api.ts` (API client), `config.ts` (public config), MSAL setup |
| `infra/` | `main.bicep`, `resources.bicep`, `modules/`, `main.uat.bicepparam`, `main.prod.bicepparam` |
| `.github/workflows/ci.yml` | CI (backend + frontend jobs) |
| `docs/` | This document + `ENVIRONMENT_RELEASES.md`, `CUSTOM_DOMAIN_SETUP.md`, `DEPLOYMENT_WORKFLOW.md`, `DEPLOYMENT_RUNBOOK.md`, `API.md`, `RELEASE_NOTES.md`/`HANDOVER_EMAIL.md`/`USER_MANUAL.md` (on their respective unmerged branches), `DERIVED_ACCESS_IMPLEMENTATION.md`, `ROLE_RELATIONSHIP_ARCHITECTURE.md`, `EMPLOYEE_CLIENT_MODEL.md`, `BAMBOOHR_*`, `UI_PARITY.md`, `CALENDAR_PARITY.md`, `DASHBOARD_VISIBILITY_MATRIX.md`, `AUTHORIZATION_MATRIX.md` (stale) |

### 23.3 API index

See §5 for the full inventory (Method | Route | Purpose | Auth | Role/scope | Request | Response | Service). Routers, all under `/api/v1`: `me`, `staff`, `dashboard`, `leave`, `calendar`, `config` (public), `dev` (dev only), `admin`, `admin/data-explorer`. Health: `/health/live`, `/health/ready` (no prefix).

### 23.4 Table index

See §6 for the data dictionary. The 18 tables: `users`, `clients`, `employees`, `employee_client_assignments`, `user_client_assignments`, `manager_employee_assignments`, `client_managers`, `employee_client_assignment_managers`, `derived_access_grants`, `derived_access_suppressions`, `portal_preassignments`, `view_as_sessions`, `leave_types`, `leave_balance_snapshots`, `leave_requests`, `portal_announcements`, `audit_events`, `sync_runs`, `sync_locks`. *(Data Explorer exposes a curated 13-table subset.)*

### 23.5 Environment URL index

Web and API base URLs, custom domains and Azure resource names per environment are in `docs/CUSTOM_DOMAIN_SETUP.md` and `docs/ENVIRONMENT_RELEASES.md` (not reproduced here). `ENVIRONMENT` strings: Dev `azure-dev`, UAT `uat`, Prod `prod`.

### 23.6 Diagram index

| ID | Title | Section |
|---|---|---|
| D1 | System context | §2 |
| D2 | Application / container architecture | §3 |
| D3 | Request / data-flow sequence | §3 |
| D4 | Frontend navigation / screen map | §4 |
| D5 | Deployment topology | §13 |
| D6 | Database ER | §6 |
| D7 | Authentication sequence | §12 |
| D8 | Authorization / access-decision workflow | §9 |
| D9 | Role-scope derivation workflow (`compute_scope`) | §9 |
| D10 | View-As lifecycle | §10 |
| D11 | BambooHR sync sequence | §11 |
| D12 | Employee-sync business workflow | §11 |
| D13 | CI/CD & promotion | §15 |
| D14 | Migration lifecycle | §7 |
| D15 | Incident / rollback decision | §18 |

### 23.7 Table index (document tables)

Document control; Approval & ownership; Revision history; §4 route inventory; §4 screenshot register; §5 middleware stack; §5 API inventory; §6 data dictionary (per table); §6 BambooHR-ID vs Employee-Number; §7 migration chain; §9 identity claims; §9 roles & scope; §9.4 access matrix; §9.7 enforcement layers; §11.7 field mapping; §11.5 DRY_RUN vs LIVE; §13.2 environment comparison; §13.3 configuration responsibility; §14.1 backend env vars; §14.2 frontend build vars; §16.3 release-test matrix; §17.2 troubleshooting; §18.1 backup assets; §18.2 recovery scenarios; §21 technical debt; §22.1 ownership; §22.2 handover checklist; §23.1 glossary.

### 23.8 Configuration variable index

§14.1 (backend, names only) and §14.2 (frontend `NEXT_PUBLIC_*`). Secret-bearing: `DATABASE_URL`, `BAMBOO_API_KEY`, `BAMBOO_COMPANY_DOMAIN`, `APPLICATIONINSIGHTS_CONNECTION_STRING` — all Key Vault references, never in source or in this document.

### 23.9 Release / tag history

| Tag | Commit | Environment | Date |
|---|---|---|---|
| `dev-2026-08-30` | `8688fe9` | Dev | 2026-08-30 |
| `uat-2026-08-30` | `8688fe9` | UAT | 2026-08-30 |
| `prod-2026-08-30` | `8688fe9` | Prod | 2026-08-30 |

Post-release, `develop` advanced with docs-only commits and the production deployment infra/docs port (`0751e49`, merge `2abc0eb`). Authoritative record: `docs/ENVIRONMENT_RELEASES.md`.

### 23.10 Revision history

See the front-matter revision-history table. This edition (v2.0) rewrites the previous short handover into the end-to-end system reference.

### 23.11 Related documents

`docs/ENVIRONMENT_RELEASES.md`, `docs/CUSTOM_DOMAIN_SETUP.md`, `docs/RELEASE_NOTES.md` and `docs/HANDOVER_EMAIL.md` (on the `docs/release-handover` branch), `docs/USER_MANUAL.md` (on the `docs/user-manual` branch, PR #3), `docs/DERIVED_ACCESS_IMPLEMENTATION.md`, `docs/ROLE_RELATIONSHIP_ARCHITECTURE.md`, `docs/EMPLOYEE_CLIENT_MODEL.md`, `docs/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md`, `docs/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md`, `docs/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md`, `docs/UI_PARITY.md`, `docs/CALENDAR_PARITY.md`, `docs/DASHBOARD_VISIBILITY_MATRIX.md`, `FLOW.md`, `CONTRIBUTING.md`, `AGENTS.md`. **Stale:** `docs/AUTHORIZATION_MATRIX.md` (superseded by §9).

---

*End of document.*
