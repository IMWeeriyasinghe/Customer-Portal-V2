# Diji Customer Portal — End-to-End Build Context and Delivery Flow

> **Authority:** This file is the build-authoritative context for the new standalone Diji Customer Portal.
> **Deadline:** A working development build must be complete by the morning following 18 August 2026. UAT, Azure hosting, production hardening, and handover follow immediately.
> **Primary rule:** Preserve functional and visual parity with the existing Power Pages portal, then improve usability where safe. Do not redesign the product into an unrelated interface.

## 1. Agent operating contract

You are implementing a production replacement for an existing Power Pages/Dataverse customer portal. This repository is a new project, but it may contain cloned legacy frontend and FastAPI code for reference.

Before changing code:

1. Read this file completely.
2. Read all repository instructions (`AGENTS.md`, `README.md`, environment examples, architecture documents, migrations, and tests).
3. Inventory the repository with actual paths; never assume the clone matches paths shown in legacy documents.
4. Run the existing applications and tests, if possible, before modifying them.
5. Identify which source belongs to:
   - the legacy Power Pages frontend;
   - the legacy FastAPI/BambooHR-to-Dataverse service;
   - the new Next.js frontend;
   - the new FastAPI API.
6. Create or update `docs/REPOSITORY_INVENTORY.md` with the discovered paths, startup commands, environment dependencies, reusable modules, and obsolete modules.
7. Work vertically in testable slices. Do not build disconnected screens over mock data while authorization and schema remain undefined.
8. Do not remove, weaken, or silently reinterpret a requirement to meet the deadline. If blocked, implement a safe explicit fallback and record the blocker.
9. Do not overwrite or deploy over the legacy production service.
10. Never commit credentials, tokens, connection strings, tenant secrets, BambooHR API keys, Graph credentials, or live personal data.

### Definition of “new project”

The new project is not a blind copy and not a blind rewrite. It is:

> A clean Next.js + FastAPI + Azure SQL application that selectively ports proven BambooHR and Graph integration rules, while removing Power Pages, Dataverse, Liquid, FetchXML, Web Role, OData, and legacy impersonation dependencies.

## 2. Current state and target state

### Current state

The live/reference solution distributes behaviour across Power Pages, Liquid, JavaScript, FetchXML, Dataverse tables and permissions, Power Automate, a FastAPI integration service, Microsoft Graph, BambooHR, SharePoint, Entra registrations, and Azure configuration.

The existing portal already provides the UX benchmark and business evidence. It must be studied, not copied mechanically.

Known current concepts include:

- Portal Admin based on a Contact admin flag.
- Standard client-linked users via client-user assignments.
- Assigned Staff views.
- Employee details and leave data.
- Admin client selection and impersonation/view-as behaviour.
- BambooHR employee, client-assignment, leave, and identity-related synchronization.
- Existing Dijital Team branding and layout.
- Known duplicate/current-assignment and security problems that must not be reproduced.

### Target state

```mermaid
flowchart TB
    USER["Portal user"] --> ENTRA["Microsoft Entra sign-in"]
    ENTRA --> WEB["Next.js portal"]
    WEB --> API["FastAPI API"]
    API --> AUTH["Authorization service"]
    API --> SQL["Azure SQL"]
    API --> BAMBOO["BambooHR"]
    API --> GRAPH["Microsoft Graph"]
    API --> SP["SharePoint / documents"]
    AUTH --> AUDIT["Audit events"]
```

The browser never connects directly to Azure SQL, BambooHR, Graph, or protected SharePoint APIs. FastAPI validates identity and enforces record scope on every protected request.

## 3. Fixed technology and deployment decisions

| Area | Decision |
|---|---|
| Frontend | Next.js with TypeScript |
| Backend | New FastAPI application |
| ORM/schema | SQLAlchemy 2.x + Alembic |
| Database | Azure SQL; local supported database only for development/tests |
| Authentication | Microsoft Entra ID using environment-specific app registrations |
| Authorization | FastAPI policy/service layer using SQL relationships |
| Container registry | Existing ACR may be reused |
| Container image | New repository/name; never overwrite the legacy image |
| Environments | Physically separate Dev, UAT, and Production configuration and databases |
| Promotion | Build once; promote the same immutable image/version Dev → UAT → Prod |
| Secrets | Azure Key Vault or protected application settings |
| Legacy backend | Remains operational and unchanged until controlled cutover |

Suggested image name:

```text
diji-customer-portal-api:<git-commit-sha>
```

Suggested services:

```text
app-dt-customer-portal-api-dev
app-dt-customer-portal-api-uat
app-dt-customer-portal-api-prod

app-dt-customer-portal-web-dev
app-dt-customer-portal-web-uat
app-dt-customer-portal-web-prod
```

Names must be confirmed against the actual Azure naming convention before provisioning.

## 4. UI preservation and enhancement mandate

The legacy Power Pages portal is the visual and interaction benchmark.

### Required inspection

The agent must inspect the existing site assets and, where access is available, run or view the existing portal. Capture in `docs/UI_PARITY.md`:

- global header, navigation, footer, page shell, spacing, colours, typography, icon style, and responsive behaviour;
- dashboard cards and information hierarchy;
- Assigned Staff list/table/card behaviour;
- employee details layout;
- leave balances and leave requests;
- admin client selector and view-as experience;
- loading, empty, error, unauthorized, and session-expired states;
- desktop and mobile behaviour;
- screenshots or precise source references for each benchmark page.

If live access is unavailable, use the cloned Power Pages templates, CSS, JavaScript, screenshots, and documentation. Record unavailable evidence as a blocker; do not invent the old UI.

### UI rules

1. Preserve Dijital Team identity, familiar navigation, terminology, and core page hierarchy.
2. Preserve all business-visible data and actions unless this file explicitly removes them.
3. Improvements are welcome when they improve clarity, speed, responsiveness, accessibility, feedback, or consistency.
4. Do not introduce a radically different dashboard, design language, menu structure, or workflow merely because a UI library makes it easy.
5. Build reusable design tokens and components rather than scattering legacy hex codes and one-off CSS.
6. Meet WCAG-oriented basics: semantic controls, keyboard access, visible focus, labels, sufficient contrast, useful validation, and sensible responsive layouts.
7. Never treat hidden UI as authorization. The API must independently enforce access.
8. When parity and enhancement conflict, preserve the business workflow and familiar mental model; document the enhancement.

### UI acceptance standard

For each rebuilt screen, add a parity record:

| Item | Legacy behaviour | New behaviour | Status | Intentional enhancement |
|---|---|---|---|---|
| Navigation | Evidence from legacy | Implemented result | Pass/Fail | Explanation |
| Data fields | Evidence from legacy | Implemented result | Pass/Fail | Explanation |
| Actions | Evidence from legacy | Implemented result | Pass/Fail | Explanation |
| Role visibility | Evidence from legacy | Implemented result | Pass/Fail | Explanation |
| Responsive state | Evidence from legacy | Implemented result | Pass/Fail | Explanation |

## 5. Authoritative role and access model

### Roles

- `PORTAL_ADMIN`: global administrative access; may use audited view-as.
- `CLIENT_USER`: sees permitted data for explicitly assigned client(s).
- `CLIENT_MANAGER`: assigned to a client with either client-wide or team-scoped employee visibility.
- `DIJI_CS`: supports clients; many Diji CS users may support one client and one Diji CS user may support many clients.
- `DIJI_BP`: supports employees/team members, not clients directly.

Authentication proves who the user is. A role code alone does not automatically grant client or employee access. Access requires the matching active relationship.

### Relationship rules

| Actor | Required relationship | Permitted scope |
|---|---|---|
| Portal Admin | Active global admin role | Global; all actions audited |
| Client User | Active user-client assignment | Assigned client workforce/data allowed by product policy |
| Client Manager, client-wide | Active client assignment with `CLIENT_WIDE` | All current employees of that client |
| Client Manager, team-scoped | Active client assignment with `TEAM_SCOPED` plus explicit manager-employee assignments | Explicit employees only |
| Diji CS | Active Diji CS user-client assignment | Assigned clients only |
| Diji BP | Active BP-employee assignment | Supported employees only |

Fail-closed rules:

- A team-scoped manager with no team members sees zero employees, never the whole client.
- An inactive, expired, or revoked relationship grants no access.
- A client identifier supplied by the browser never expands the authenticated scope.
- BambooHR `supervisorEId` may propose a BP candidate but must not silently grant access.
  **(Superseded 2026-09-02 — see `docs/DERIVED_ACCESS_ROLLOUT.md` §1: the owner has confirmed
  BambooHR "Reports To" / Reporting Manager / Supervisor == Portal Business Partner, so a
  resolved Reports-To identity now derives employee-level BP access directly, materialised
  behind default-off kill switches, fully audited, and independently revocable via admin
  suppression. Client Manager remains a separate, team-scoped BambooHR Client Details
  relationship.)**
- Email may help match/preassign a user, but Entra object ID is the trusted identity after login.
- Temporary Graph or BambooHR failures must not erase previously verified access data.
- No admin impersonation through query-string flags or client-side variables.

### Audited view-as

The authenticated actor always remains the Portal Admin. Starting view-as creates a server-side `view_as_session` with target, reason, start/end, and actor. API responses include both actor and effective scope context where relevant. View-as cannot grant write operations beyond the admin policy and must be visible in the UI.

## 6. Azure SQL launch schema

Implement version-controlled migrations for the following normalized model. Do not recreate Dataverse table shapes one-to-one.

> **Revision note (Gate 1, 2026-08-18):** the original design carried separate `roles`/`user_roles` tables, a separate `sync_steps` table, and an `external_id_map` table from day one. Repository discovery confirmed the only global (non-client-scoped) role in the real model is Portal Admin, so a generic two-table RBAC layer was replaced with a single `users.is_portal_admin` flag; `sync_steps` was folded into a `sync_runs.step_results` JSON column since no per-stage independent retry/query requirement was identified; `external_id_map` was dropped until a concrete Dataverse migration-traceability need is confirmed. A `portal_announcements` table was added — it was missing from the original list even though it backs the legacy Dashboard's hero/news feed, a real P0 capability distinct from `audit_events`. `roles`/`user_roles`/`sync_steps`/`external_id_map` may be reinstated later if a real requirement emerges; this is a leaner launch schema, not a removal of capability.

| Table | Purpose / essential constraints |
|---|---|
| `users` | Canonical portal identity; unique `entra_object_id`; normalized email indexed; `is_portal_admin` boolean for the one global role |
| `clients` | Canonical clients; stable Bamboo/client source identifier unique where present |
| `user_client_assignments` | Client User, Client Manager, and Diji CS relationships via an `assignment_type` enum (`CLIENT_USER`, `CLIENT_MANAGER`, `DIJI_CS`); Client Manager rows carry a `manager_scope` (`CLIENT_WIDE`/`TEAM_SCOPED`); prevents duplicate active relationship |
| `employees` | One record per Bamboo employee; unique `bamboo_employee_id` |
| `employee_client_assignments` | Current and historical employee-client relationships; idempotent source key |
| `employee_bp_assignments` | BP-to-employee relationship; launch default is one active BP per employee |
| `manager_employee_assignments` | Team members for a team-scoped Client Manager relationship |
| `leave_types` | Bamboo leave categories and source unit |
| `leave_balance_snapshots` | Time-stamped employee/client/type balance; retains source unit |
| `leave_requests` | Unique Bamboo request, employee/client/type/status/dates/amount/unit |
| `portal_preassignments` | Approved access intent before first Entra login |
| `sync_runs` | One integration execution, counts, status, correlation ID, sanitized failure, and a `step_results` JSON column carrying per-stage detail |
| `audit_events` | Append-only security/administration actions and correlation context |
| `view_as_sessions` | Server-side admin view-as lifecycle |
| `portal_announcements` | Admin-managed Dashboard hero/news content; display area, start/end date window, active flag, sort order — required for Dashboard P0 parity |

Deferred, added only when a concrete need is confirmed: `sync_steps` (independent per-stage retry/query, if `sync_runs.step_results` proves insufficient), `external_id_map` (Dataverse migration traceability, if record-level tracing is required during cutover reconciliation), `roles`/`user_roles` (if a second global role is ever needed beyond Portal Admin).

```mermaid
erDiagram
    USERS ||--o{ USER_CLIENT_ASSIGNMENTS : receives
    CLIENTS ||--o{ USER_CLIENT_ASSIGNMENTS : scopes
    EMPLOYEES ||--o{ EMPLOYEE_CLIENT_ASSIGNMENTS : has
    CLIENTS ||--o{ EMPLOYEE_CLIENT_ASSIGNMENTS : contains
    USERS ||--o{ EMPLOYEE_BP_ASSIGNMENTS : supports
    EMPLOYEES ||--o{ EMPLOYEE_BP_ASSIGNMENTS : receives
    USER_CLIENT_ASSIGNMENTS ||--o{ MANAGER_EMPLOYEE_ASSIGNMENTS : defines
    EMPLOYEES ||--o{ MANAGER_EMPLOYEE_ASSIGNMENTS : includes
    EMPLOYEES ||--o{ LEAVE_BALANCE_SNAPSHOTS : owns
    CLIENTS ||--o{ LEAVE_BALANCE_SNAPSHOTS : scopes
    LEAVE_TYPES ||--o{ LEAVE_BALANCE_SNAPSHOTS : categorizes
    EMPLOYEES ||--o{ LEAVE_REQUESTS : makes
    CLIENTS ||--o{ LEAVE_REQUESTS : scopes
    LEAVE_TYPES ||--o{ LEAVE_REQUESTS : categorizes
    USERS ||--o{ AUDIT_EVENTS : performs
    USERS ||--o{ VIEW_AS_SESSIONS : starts
    USERS ||--o{ PORTAL_ANNOUNCEMENTS : authors
```

Use database constraints plus service validation. At minimum implement foreign keys, unique stable source identifiers, appropriate indexes, timestamps, status/effective-date fields, and concurrency-safe idempotent upserts.

## 7. Backend reuse boundary

### Selectively port and test

- BambooHR authentication and HTTP client behaviour.
- Pagination and custom-report retrieval.
- Employee directory, Client Details, and job-information fallback retrieval.
- Leave types, balances, and time-off requests.
- Retry/backoff, throttling, and sanitized error handling.
- Stable Bamboo employee identity and source-key generation.
- Client Details as authoritative employee-client assignment source.
- Internal Bench handling.
- Historical assignment closure instead of deletion.
- Empty source values not overwriting valid values.
- Missing-employee deletion disabled by default.
- Dry-run, reconciliation, duplicate prevention, and idempotent sync behaviour.
- Useful Graph guest/disabled/ambiguous-identity edge-case tests.

### Do not port

- Dataverse repository/OData code and payload shapes.
- Dataverse entity-set names or choice-number constants.
- Contact, `adx_externalidentity`, Web Role, Liquid, FetchXML, or table-permission assumptions.
- `ds_clientuserassignment`, `ds_portalroleassignment`, or legacy preassignment writes.
- Filesystem status files/locks as the production coordination mechanism.
- Fail-open API-key behaviour.
- Query-string impersonation.
- Hardcoded environment configuration or secrets.

### Integration transformation

```text
Legacy
Fetch source → build Dataverse payload → write Dataverse

Target
Fetch source → normalize internal DTO → apply business rules
             → SQL repository upsert → sync/audit result
```

## 8. Required application capabilities

### P0 user-facing capabilities

1. Microsoft sign-in and sign-out.
2. Session/token handling with clear unauthorized and expired-session behaviour.
3. Current-user context (`/me`) with roles, client relationships, and effective scope.
4. Dashboard matching existing key information and navigation.
5. Assigned Staff list with search/filter/pagination as supported by the legacy portal.
6. Employee detail view using canonical employee plus current client assignment.
7. Leave balances with source units preserved.
8. Leave request/history view.
9. Correct empty, loading, error, and access-denied states.
10. Responsive UI consistent with the legacy portal.

### P0 admin capabilities

1. View users, roles, clients, employees, and active relationships.
2. Grant/revoke client relationships for Client User, Client Manager, and Diji CS.
3. Configure Client Manager scope and explicit team members.
4. Grant/revoke Diji BP employee assignments.
5. Manage or consume approved preassignments.
6. Start/end audited view-as with a mandatory reason.
7. View sync run/step status and sanitized failures.
8. Trigger an authorized controlled sync/dry run if included in current operational scope.
9. View relevant audit history.

### P0 API catalogue

Exact REST shapes may be refined, but capability and authorization cannot be removed:

```text
GET    /health/live
GET    /health/ready
GET    /api/v1/me
GET    /api/v1/dashboard
GET    /api/v1/staff
GET    /api/v1/staff/{employee_id}
GET    /api/v1/staff/{employee_id}/leave-balances
GET    /api/v1/staff/{employee_id}/leave-requests

GET    /api/v1/admin/users
GET    /api/v1/admin/clients
GET    /api/v1/admin/relationships
POST   /api/v1/admin/user-client-assignments
PATCH  /api/v1/admin/user-client-assignments/{id}
POST   /api/v1/admin/manager-employee-assignments
PATCH  /api/v1/admin/manager-employee-assignments/{id}
POST   /api/v1/admin/employee-bp-assignments
PATCH  /api/v1/admin/employee-bp-assignments/{id}
POST   /api/v1/admin/view-as
DELETE /api/v1/admin/view-as/{session_id}
GET    /api/v1/admin/audit-events
GET    /api/v1/admin/sync-runs
POST   /api/v1/admin/sync-runs
```

Use a consistent response/error contract, pagination, validation, correlation IDs, and OpenAPI documentation. Do not reveal secrets or raw upstream error bodies.

## 9. Authentication and configuration

Use separate registrations and settings for Dev, UAT, and Production. The existing server-side UAT Graph registration must not be exposed as a public Next.js client registration.

Required categories of configuration:

- Entra tenant/authority, frontend client ID, API audience/scope, and allowed issuers.
- Azure SQL connection.
- BambooHR endpoint/credential and safe sync flags.
- Graph server-side credential where required.
- SharePoint target and credential where required.
- CORS/allowed origins.
- environment name, logging, telemetry, and feature flags.

Startup must fail closed when required production configuration is missing or insecure. `.env.example` may contain names and safe placeholders only.

## 10. Synchronization and data integrity flow

```mermaid
sequenceDiagram
    participant J as Scheduler/Admin
    participant A as FastAPI
    participant B as BambooHR
    participant S as Azure SQL
    participant O as Audit/Sync log
    J->>A: Start controlled sync
    A->>O: Create sync run
    A->>B: Fetch source datasets
    B-->>A: Employees, clients, assignments, leave
    A->>A: Normalize and validate
    A->>S: Idempotent transactional upserts
    A->>O: Record steps and counts
    A-->>J: Correlation ID and result
```

Mandatory behaviours:

- Processing order must respect dependencies: leave types/clients → employees → employee-client assignments → leave data → derived proposals/reconciliation.
- A failure to retrieve Client Details does not mean there are no clients; do not close assignments on ambiguous source failure.
- Preserve history; close relationships using dates/status rather than destructive deletion.
- Record created, updated, skipped, failed, and duplicate counts.
- Support dry-run/reconciliation before enabling scheduled production writes.
- Old and new backends may both read BambooHR during parallel validation, but must write to different stores and must not generate duplicate downstream messages/actions.

## 11. Repository target

Adapt this structure to the actual clone without unnecessary churn:

```text
diji-customer-portal/
├── apps/
│   ├── web/                      # Next.js
│   └── api/                      # FastAPI
│       ├── app/
│       │   ├── api/
│       │   ├── core/             # config, auth, authorization
│       │   ├── models/
│       │   ├── schemas/
│       │   ├── repositories/
│       │   ├── services/
│       │   ├── integrations/     # bamboo, graph, sharepoint
│       │   └── main.py
│       └── tests/
├── database/
│   ├── migrations/
│   └── seed/                     # synthetic Dev/UAT only
├── tests/
│   ├── authorization/
│   ├── integration/
│   └── e2e/
├── infrastructure/
│   ├── dev/
│   ├── uat/
│   └── prod/
├── docs/
├── FLOW.md
└── README.md
```

Maintain one authoritative codebase. Never create environment-specific branches of business logic.

## 12. Implementation sequence for the overnight build

The deadline requires strict priority. Complete each vertical gate before polishing later work.

### Gate 0 — Discover and prove the baseline

- Inventory clone and legacy reference assets.
- Run existing backend/frontend and record results.
- Identify reusable BambooHR modules and all Dataverse coupling.
- Record legacy UI pages/components and screenshots/references.
- Confirm package managers, versions, lint/test/build commands.
- Create a short gap list; do not spend hours rewriting documentation.

**Exit:** `docs/REPOSITORY_INVENTORY.md` and `docs/UI_PARITY.md` exist and real app commands are known.

### Gate 1 — Foundation

- Establish clean app boundaries.
- Add typed configuration with fail-closed production validation.
- Add structured logs and correlation middleware.
- Implement SQLAlchemy models and first Alembic migration.
- Add synthetic seed data.
- Implement live/readiness health endpoints.
- Establish CI/local quality commands.

**Exit:** database can be created from zero; API starts; health checks and model tests pass.

### Gate 2 — Identity and authorization first

- Validate Entra JWT issuer, audience, signature, expiry, and subject/object ID.
- Implement user provisioning/preassignment activation policy.
- Implement centralized scope calculation.
- Add role/relationship authorization dependencies.
- Add audit helper and server-side view-as session model.
- Write authorization matrix tests before exposing real data.

**Exit:** cross-client and cross-employee requests fail in automated tests; `/me` returns correct scope.

### Gate 3 — Data and integration

- Port isolated BambooHR client/normalizers.
- Implement SQL repositories and transactional idempotent upserts.
- Implement clients, employees, current/history assignments, leave types/balances/requests.
- Implement sync run/step logging and dry run.
- Add fixture-based integration tests; no live upstream dependency in normal CI.

**Exit:** repeated fixture sync creates no duplicates; known assignment and leave results reconcile.

### Gate 4 — Portal vertical slice

- Build the parity-based page shell and navigation.
- Implement sign-in/session wiring.
- Implement dashboard, Assigned Staff, employee details, balances, and leave history against real API contracts.
- Add loading/empty/error/denied states and responsive behaviour.
- Do not use client-only filtering as a security control.

**Exit:** each non-admin role sees only expected synthetic data through UI and direct API calls.

### Gate 5 — Administration

- Relationship management for Client User, Client Manager, Diji CS, and Diji BP.
- Team-scoped employee selection with same-client validation.
- Audited view-as start/exit.
- Sync status and audit views.
- Confirm destructive actions require deliberate confirmation and use revoke/close semantics.

**Exit:** admin scenarios work; all mutations appear in audit history; view-as is visible and bounded.

### Gate 6 — Morning release candidate

- Run backend tests, frontend tests, typecheck, lint, production builds, migration-up/down or forward-safety tests, and end-to-end smoke tests.
- Review dependency vulnerabilities and resolve launch-critical findings safely.
- Verify no secrets or real personal data are committed.
- Produce container image(s) and local deployment proof.
- Update README/runbook, known blockers, and exact UAT deployment inputs.
- Capture parity evidence for major screens.

**Exit:** a reproducible release candidate exists with commit SHA, migration revision, test evidence, and explicit remaining external dependencies.

## 13. Mandatory authorization tests

At minimum automate these cases:

1. Unauthenticated request → `401`.
2. Authenticated user with no active relationship → empty/denied scope, never global data.
3. Client User for Client A cannot access Client B or alter a query parameter to do so.
4. Diji CS with Clients A and B sees both, not Client C.
5. Client-wide Manager sees current employees of that client only.
6. Team-scoped Manager sees only explicitly related employees.
7. Team-scoped Manager with no team sees zero employees.
8. Diji BP sees only actively assigned employees.
9. Expired/revoked relationships grant no access.
10. Portal Admin can access admin APIs; non-admin receives `403`.
11. View-as creates/ends an audit session and never changes authenticated actor identity.
12. Invalid target IDs, guessed IDs, bulk endpoints, exports, and detail endpoints enforce identical scope.
13. Duplicate active relationship creation is rejected or idempotently resolved.
14. Repeated sync does not duplicate employee, assignment, leave, or client records.
15. Temporary upstream failure does not erase valid assignments or verified identities.

## 14. Production-readiness checklist

### Application

- Production frontend and API builds succeed.
- No debug bypass, mock authentication, or dev secret works in UAT/Prod.
- API OpenAPI exposure follows environment policy.
- Timeouts, retry limits, pagination, and payload limits are configured.
- Error responses contain correlation IDs but no secrets/internal stack traces.

### Database

- Clean migration and upgrade of an existing database are tested.
- Foreign keys, uniqueness, indexes, and effective-date validation are present.
- UAT/Prod backup and rollback procedure is documented.
- Destructive schema changes use a staged backward-compatible approach.

### Security

- Entra validation fails closed.
- All protected endpoints have explicit authorization.
- CORS and allowed hosts are environment-restricted.
- Secrets reside outside Git.
- Audit records cover access mutation, BP/manager changes, sync trigger, and view-as.
- Logs redact tokens, credentials, and sensitive personal values.

### Operations

- Health/readiness checks distinguish process health from database dependency health.
- Deployment uses immutable image/version identifiers.
- Environment settings and app registrations are separate.
- Monitoring/alerts and rollback owner are identified.
- Legacy service remains available until accepted cutover.

### UX

- Core screens pass legacy parity review.
- Enhancements are documented, intentional, and do not change access meaning.
- Keyboard, focus, responsive, loading, empty, error, and denied states are verified.

## 15. Dev → UAT → Production flow

```mermaid
flowchart TB
    REPO["Single Git source"] --> TEST["Test and build once"]
    TEST --> IMAGE["Immutable release image/version"]
    IMAGE --> DEV["Dev app + Dev SQL"]
    DEV --> UAT["UAT app + UAT SQL"]
    UAT --> ACCEPT["Business + security acceptance"]
    ACCEPT --> PROD["Prod app + Prod SQL"]
    UAT -->|"Defect"| REPO
```

Rules:

- Fix defects in source/Dev and promote again; never create UAT-only code or database changes.
- Apply the matching Alembic revision before/with the matching API release using a controlled job.
- Back up UAT/Production before risky migration.
- Promote the exact accepted build; do not rebuild for Production.
- Run post-deployment smoke tests and retain a rollback version.

## 16. Cutover strategy

1. Keep Power Pages and the legacy FastAPI/Dataverse sync operational.
2. Run the new SQL sync in controlled/dry-run mode.
3. Reconcile representative clients, employees, assignments, leave, roles, and scopes.
4. Complete UAT with named role scenarios.
5. Migrate/activate approved access relationships.
6. Freeze or coordinate writes during final migration.
7. Deploy accepted application/database revision.
8. Switch routing/domain only after smoke tests.
9. Retain the old portal read-only/available for an agreed rollback window.
10. Disable legacy schedules only after acceptance and downstream duplication checks.

## 17. External information and access required

Do not block local development on these; use safe interfaces, fixtures, and placeholders. Clearly list which are required for UAT/Production:

- Actual clone/source location and legacy portal access/screenshots.
- Dev/UAT/Prod Azure subscription/resource group naming.
- Existing ACR name and push/deploy permission.
- App Service/container hosting decision and plans.
- Azure SQL server/database provisioning and credentials/managed identity.
- Entra app registrations, redirect URLs, scopes, tenant IDs, and admin consent.
- BambooHR non-production/live credentials and allowed operations.
- Graph application credential/permissions if still needed server-side.
- SharePoint site/library and permission model.
- DNS/custom domain and TLS ownership.
- Monitoring workspace and alert recipients.
- Final business decision on whether one employee may have more than one active Diji BP.
- Confirmation of P0 document features and any legacy page not represented in available evidence.

## 18. Scope control for the morning deadline

The morning promise applies to a development-complete release candidate, not an unverified claim that external UAT/Production infrastructure is already approved.

P0 cannot be traded away: identity, authorization, schema integrity, core staff/leave experience, admin relationships, auditability, repeatable build/migration, and critical tests.

If time remains, prioritize:

1. visual polish that preserves parity;
2. richer filters/export only with server-side authorization;
3. performance tuning based on measured queries;
4. additional admin convenience;
5. nonessential animations or cosmetic redesign last.

Do not hide unfinished critical work behind static/mock UI. Mark incomplete capabilities and external blockers honestly in `docs/DELIVERY_STATUS.md`.

## 19. Required handover artifacts

Before declaring development complete, update or create:

- `README.md` — exact setup, run, test, build, migration, seed, and container commands.
- `FLOW.md` — this authoritative context, updated only for confirmed decisions.
- `docs/REPOSITORY_INVENTORY.md` — actual paths and reuse/discard findings.
- `docs/UI_PARITY.md` — legacy-to-new screen evidence.
- `docs/API.md` or generated OpenAPI reference.
- `docs/AUTHORIZATION_MATRIX.md` — roles, relationships, endpoint policies, tests.
- `docs/DEPLOYMENT_RUNBOOK.md` — Dev/UAT/Prod inputs, migration, deploy, smoke, rollback.
- `docs/DATA_MIGRATION_RECONCILIATION.md` — mapping, counts, duplicates, validation.
- `docs/DELIVERY_STATUS.md` — completed, tested, blocked, deferred, and owners.
- `.env.example` — safe variable names only.
- Alembic migrations and synthetic seed data.
- Automated test suites and a recorded final command/result summary.

## 20. Completion report format

The implementing agent’s final response must report evidence, not only “done”:

1. What was implemented.
2. Legacy modules inspected and which logic was reused.
3. Legacy UI pages inspected and parity/enhancements delivered.
4. Actual frontend/backend/database paths.
5. Migration revision and database used for validation.
6. Commands run and pass/fail totals.
7. Production build/container result and immutable version/commit.
8. Known blockers requiring IT/admin input.
9. Deferred non-P0 items.
10. Exact next commands for UAT deployment.

## 21. Final governing principles

- Business requirements in this file outrank incidental legacy implementation.
- The existing portal governs parity evidence, not the new security architecture.
- One user, one employee, and one client record; model relationships instead of duplicating people.
- Entra authenticates; FastAPI authorizes; Azure SQL stores normalized application state.
- Reuse proven source/integration rules, not Dataverse coupling.
- Every access path must be server-enforced and testable.
- Preserve history and audit administrative activity.
- Build once and promote the same release.
- Enhance the interface where it improves the experience, but keep the existing portal recognizable.
- The legacy system stays intact until the replacement is reconciled, accepted, and cut over safely.

## 22. Confirmed implementation decisions (post-build addendum)

Decisions made during implementation that clarify or extend this spec,
recorded here rather than left implicit in commit history. See
`docs/DELIVERY_STATUS.md` for current pass/fail status of each.

**Entra token validation must accept multiple real claim shapes for one
tenant, never by weakening validation.** A real Microsoft v2 access token
for an API with an Application ID URI can carry either `api://<guid>` or
the bare client-id GUID as `aud`, and either the v1 (`sts.windows.net`) or
v2 (`login.microsoftonline.com`) issuer, depending on how Entra minted the
token. §9's "audience" and "issuer" are each now an explicit,
tenant-scoped **allow-list** (`ENTRA_ACCEPTED_AUDIENCES`,
`ENTRA_ALLOWED_ISSUERS`), not a single string — confirmed necessary by a
real 401 against a real signed-in user, not a hypothetical.

**§5's "one user, one employee, one client record" governs canonical
identity, not visibility.** An employee legitimately assigned to more
than one client is still one `employees` row (never duplicated) and is
made visible **once per authorized client relationship** the caller
actually has, via `employee_client_assignments` (already a many-to-many
table — no schema change was needed for this). A caller authorized for
only one of an employee's clients must never learn about the others, even
incidentally while viewing that same employee.

**Internal Bench is a client-level flag, not a naming convention.**
`clients.is_internal_bench` (one boolean column — the minimum schema
change that made it an enforceable authorization boundary rather than an
accident of "nobody happened to grant that relationship"). External roles
(Client User, Client-wide Manager, Team-scoped Manager) can never see a
bench-flagged client's employees, even via a stray relationship grant;
internal roles (Diji CS, Portal Admin) can, matching §5's role model
where only Diji CS/BP/Admin are Dijital-Team-internal.

**§4's UI preservation mandate is read as "preserve branding, navigation,
and workflow," not "preserve every prior access restriction literally."**
The client filter/selector in Assigned Staff was originally built
admin-only, matching one legacy Gate 0 finding. Once Diji CS's real
multi-client model was fully exercised, restricting the selector to
admins only was narrower than the actual authorization model requires —
it now appears for any caller whose own visible data spans more than one
client. This is recorded as a deliberate, explained deviation, not a
silent drift.

**Dev-only role testing needs its own end-to-end layer, not just unit
tests.** `apps/web/e2e/role_visibility.spec.ts` (Playwright, real
browser, real running servers) uses the dev identity selector
(§14's fail-closed local bypass) specifically because no automated test
runner can complete a real interactive Entra login against a real IdP —
this is the same reasoning that justified the dev bypass's existence in
the first place, extended to the browser layer.
