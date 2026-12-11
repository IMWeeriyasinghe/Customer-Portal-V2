# Customer Portal V2 — Priority Requirements: Investigation and Final Implementation Plan (CP-01 / CP-02 / CP-03)

> Supersedes the 2026-12-10 initial investigation. Section 10 and the final clarifications below are authoritative where anything conflicts.


## Context
The investigation report `docs/plans/CP_PRIORITY_REQUIREMENTS_INVESTIGATION.md` was accepted in direction. You asked for these before approving development: the open investigations completed, business decisions captured, parallel workstreams designed and the estimate reassessed.

**On approval, the first action is to rewrite that existing document with the content below** (no new planning document). This session made no application, Git, database, Azure or BambooHR changes. Evidence was gathered only with read-only Azure CLI reads (SQL metadata, metrics, app-setting *names* and scheduler flags, log download) and repository reads.

Baseline: `develop` @ `58a0244` (v2.27.0), Alembic head `ab1c2d3e4f50`, remote `IMWeeriyasinghe/Customer-Portal-V2`.

---

## 1. Verified outstanding investigation results

### Scheduler state per environment (App Service settings, read 2026-12-10)
| Env | `BAMBOO_SYNC_SCHEDULER_ENABLED` | `ENABLE_BAMBOO_SYNC_WRITES` | What actually runs |
|---|---|---|---|
| DEV | **false** | **false** | **No BambooHR sync.** Log at 2026-12-10 14:03: "Scheduler started … (no BambooHR sync)". Paused on purpose (`docs/dev-bamboo-sync-paused`, `bcede16`). Orphan `BAMBOO_SYNC_INTERVAL_HOURS=6` |
| UAT | true | true | 4×/day, 00/06/12/18 UTC |
| PROD | true | true | 4×/day, 00/06/12/18 UTC |

The "12-hourly" figure is not from Customer Portal V2. Separate **legacy BambooHR→Dataverse** services (`app-dt-customer-portal-bamboo-sync-{dev,uat,prod}`, container image `customer-portal-bamboo-sync`) are still running. In DEV a Logic App (`logic-dt-customer-portal-bamboo-sync-dev`) runs at 00/12/18/21 Sri Lanka time. They are out of scope and must not be changed, but they use the **same BambooHR tenant**.

### Sync durations
- The last-20 `sync_runs` rows **could not be read**. The SQL servers allow Azure services only; reading them needs a temporary client-IP firewall rule, which is a configuration change and not authorised. UAT and PROD do not write application logs to the file system, and DEV is paused.
- **Proxy evidence:** per-minute DB `cpu_percent` (Azure Monitor) for 12 sync slots each in UAT and PROD, 2026-12-07 to 12-10:
  - write activity ends **4–6 min** after the slot start (typical **5 min**, min 4);
  - one PROD outlier on 12-10 00:00 had activity up to **21 min**.
- The fetch phase happens before the writes, so this approximates the total run time. It is **an estimate, not the `sync_runs` record.**
- **Exact numbers, first step of Workstream A (read-only, about 5 min):** query the last 20 rows of `sync_runs` with `sqlcmd --authentication-method ActiveDirectoryAzCli` once you authorise a temporary own-IP firewall rule (removed straight after), or read Admin → Sync history in a signed-in browser. Query: `SELECT TOP 20 source,mode,status,started_at,completed_at,DATEDIFF(second,started_at,completed_at) FROM sync_runs ORDER BY started_at DESC`.

### Azure SQL tier, auto-pause, utilisation and cost
- All three: **General Purpose Serverless Gen5**, auto-pause 60 min, min 0.5 vCore. Max vCore: PROD 1, UAT 1, DEV 2. DEV uses the free offer (`useFreeLimit=true`, `BillOverUsage`).
- `app_cpu_billed` is about **2,440 vCore-s every hour, 24/7, in all three** (30-day totals: PROD 1.758 M, UAT 1.753 M, DEV 1.371 M vCore-s). **None of the databases ever auto-pauses today**: the existing `*/30` View-As and idle-session sweeps touch the DB every 30 min.
- **Incremental cost of 30-minute PROD sync:**
  - each sync slot adds about +10 vCore-s/hour over baseline;
  - 44 extra runs/day ≈ 13 k vCore-s/month, **under 1 %** of the current ≈ 1.76 M;
  - plus more `sync_runs` and audit rows, which the existing retention job removes.
  - **No change to the auto-pause behaviour, and no material cost.** Apply your Azure price sheet to the ~13 k vCore-s figure; no unit price is assumed here.

### BambooHR API volume
- Per run: `/employees` pages + `/employees/directory` + `/reports/custom` + `/meta/time_off/types` + `/time_off/requests`, plus **one Client Details GET and one supervisor GET per active employee** (`source.py`, 8 and 5 worker threads). That is ≈ **2N + 10 calls**, where N = active employees.
- PROD 4 → 48 runs/day means ≈ 12× PROD volume. UAT stays at 4/day.
- BambooHR publishes no numeric limit; the client retries 429 responses but ignores `Retry-After` (fixed in A).
- N comes from the first `sync_runs.step_results` read.

### Lock review (`apps/api/app/services/sync/lock.py`)
- Acquire is a correct atomic compare-and-set with stale reclaim after `STALE_AFTER = 30 min`.
- **Defect:** `release_sync_lock()` clears the lock **without checking who holds it**, and there is no heartbeat. If run A goes past 30 min, run B reclaims the lock; when A finishes, A clears **B's** lock, so run C can start while B is still running.
- Raising `STALE_AFTER` alone does not fix this.
- **Fix:**
  - each acquire writes a unique holder token (`scheduled:<pid>:<uuid4>`);
  - `release` only clears when `locked_by == token`;
  - add a lightweight heartbeat that refreshes `locked_at` between orchestrator stages;
  - make `STALE_AFTER` 60 min for `bamboo_sync`.
- The HubSpot and Entra locks share the module and keep their behaviour; token release is backward-compatible.

### BambooHR write-back (docs verified 2026-12-10)
- Approve: `POST /api/v1/time-off/requests/{id}/approvals` with `{managerNote?, bypass?}`. Returns 409 when the request is not REQUESTED or the approval would bypass approvers without authority.
- Reject: `POST …/denials`, same body. A denial is final.
- Read back: `GET /api/v1/time_off/requests?id=` (supports `updatedSince` and `status`; returns `status.lastChangedByUserId`, `actions`, `updated`).
- There are no time-off webhooks.
- The deprecated `PUT …/status` is **not used**.
- **The integration user's real permissions cannot be verified read-only.** BambooHR has no permissions-introspection endpoint. The `actions.approve` / `actions.bypass` flags returned by a **read-only** `GET /time_off/requests?status=requested` with the PROD key would show it per request.
  - That is a live GET against production HR data, so it needs your explicit go-ahead.
  - Otherwise a BambooHR admin confirms the user's access level and approver/bypass rights.

---

## 2. Business decisions (answered in this session)
1. **Customer approval is FINAL.** The portal calls approvals with `bypass=true`, so the integration user **must hold BambooHR bypass authority** (hard dependency).
2. **Approvers = Client Managers + Client Users.** This means any active external relationship (`CLIENT_USER`, `CLIENT_MANAGER` client-wide, team-scoped with the employee in the team, or a derived Client Manager grant) to one of the employee's **current** clients.
   - Excluded: Business Partner-only, Organisation-wide Viewer, Diji CS and View-As.
   - The baseline `leave.view` is **not** sufficient: decisions need `leave.approve`, which is granted only through that relationship check (see §3).
3. **Back of House visibility = only a new "Portal Super Administrator" role**, assigned to Madushanka (the protected owner). Super Admin = every Portal Administrator privilege plus Back of House visibility. **Ordinary Portal Administrators, Diji CS, Organisation-wide Viewers and all customers lose Back of House visibility.**

Still open (non-technical): **none.**

---

## 3. Final recommended architecture

### CP-01 — environment-specific fixed-clock schedule
- New settings `BAMBOO_SYNC_CRON_HOUR` (default `"0,6,12,18"`) and `BAMBOO_SYNC_CRON_MINUTE` (default `"0"`) in `core/config.py`. `start_scheduler()` builds `CronTrigger(hour=…, minute=…, UTC)`.
- An invalid value is logged and falls back to the defaults; it never stops the app.
- Steady state:
  - PROD: `HOUR="*"`, `MINUTE="0,30"`.
  - UAT: defaults.
  - DEV: defaults, but the scheduler stays **disabled** (current recorded pause). Re-enabling DEV is a separate owner decision.
- DEV and UAT 30-minute verification = set the two settings temporarily, then remove them.
- Remove `bamboo_sync_interval_hours` usage notes and the orphan DEV setting (record only).
- Lock token, heartbeat and `STALE_AFTER` changes as above; `Retry-After` support in `BambooHRClient._request_with_retry`.
- **No change to stages, mappings, accruals, TOIL, lifecycle or derived access.**

### CP-02 — central eligibility, fail-closed, no fail-open window
- `employees.department` String(256), **nullable** (NULL = not yet synced). Mapped from `DEPARTMENT_FIELD` (already fetched) in `build_sync_input` → `sync_employees_stage`.
- `services/employee_eligibility.py`, **the only place the rule exists**:
  - `BACK_OF_HOUSE_DEPARTMENTS = {"dijital team"}` (normalised);
  - `is_back_of_house(dept)`;
  - `back_of_house_employee_ids(db)` (includes `department IS NULL`, i.e. fail-closed);
  - `can_view_back_of_house(permissions)`.
- RBAC:
  - new permission `employees.back_of_house.view`;
  - new role `portal_super_administrator` = every `portal_administrator` permission + that permission;
  - seeded by migration and assigned to the protected owner; follows the protected-owner safeguards in `core/protected_admin.py`.
- Enforcement (subtract `back_of_house_employee_ids` unless the caller holds the permission):
  - `compute_scope()`, final step, for every scope, **including `unrestricted`**. Add `Scope.excluded_employee_ids` so admin "all employees" queries can apply it.
  - `repositories/employees.py` admin branch of `list_visible_employees` and `get_visible_employee`.
  - `repositories/leave_reads.py` (admin `None` path).
  - `api/v1/me.py` admin counts.
  - `api/v1/data_explorer.py`.
  - Admin employee pickers and lookups in `api/v1/admin.py` (team assignments, access lookup, View-As target employees).
  - `services/impersonation.py` (View-As cannot reveal them).
- Sync and audit records stay unfiltered (operational history).
- Customer routers already 404 out-of-scope IDs (`api/v1/staff.py::_require_visible_employee`), so direct URLs are covered.
- **Activation sequence with no fail-open window:**
  1. Migration adds a NULL column and seeds the role and permission.
  2. Code ships with the flag `BACK_OF_HOUSE_EXCLUSION_ENABLED=false`. Behaviour is exactly as today: no new exposure and no outage.
  3. The next live sync populates the department for every active employee.
  4. Validate read-only: count by department, zero NULLs among active employees, the expected Back of House list confirmed by you.
  5. Set the flag to true. From then on NULL or unsynced = hidden (fail-closed).
  6. Rollback = flag false.
- Department changes take effect at the next sync. No deletion, and history is kept.

### CP-03 — customer leave approval (final, bypass)
- **Flags** (default false in every environment):
  - `BAMBOO_LEAVE_WRITEBACK_ENABLED` gates any BambooHR POST;
  - `LEAVE_APPROVAL_NOTIFICATIONS_ENABLED` gates email queueing;
  - `LEAVE_APPROVAL_UI_ENABLED` gates the endpoints and tab, exposed via `/api/v1/config`.
  - DEV and UAT mail is also limited by the existing allowlist guard in `services/mail/transport.py`.
- **Discovery:**
  - reuse the sync. `get_time_off_requests` gets a second call with `status=requested` covering today → 31 Dec next year, so **future-year** pending requests are captured;
  - store `bamboo_updated_at`, `bamboo_last_changed_by`, `approve_action` and `bypass_action` on `leave_requests` (new nullable columns);
  - existing current-year rows and display rules are unchanged.
- **Ledger:**
  - `leave_approval_decisions`: unique per `leave_request_id` while active; state `submitting | confirmed | failed | unknown | superseded`; actor, client, decision, note, timestamps, BambooHR response code, correlation ID;
  - `leave_approval_notifications`: unique `(leave_request_id, recipient_user_id, request_version)`.
- **Authority:** `can_decide_leave(db, user, scope, leave_request)` in `services/leave_approval.py`. It requires all of the following:
  - the employee is visible, eligible (not Back of House), active, and status is `requested`;
  - the user has an approving relationship (§2.2) to one of the employee's **current** clients;
  - for a multi-client employee, any authorised client's approver may act; the first decision wins;
  - no View-As (`require_no_active_view_as`);
  - all three flags are on.
  - Client IDs supplied in the body are ignored.
- **Decision flow (`POST /api/v1/leave/requests/{id}/decision`):**
  1. Authorise.
  2. Insert the ledger row in state `submitting` (the unique index means one winner; anyone else gets 409 "already being handled").
  3. Live GET of the request: if it is not `requested`, mark `superseded` and show "already handled".
  4. POST approvals or denials with `bypass=true` and `managerNote="<Portal> decision by <name>, <client>"`.
  5. GET again to confirm, then mark `confirmed` and update the `LeaveRequest`.
  6. Write the audit event.
  - **Ambiguous failure** (timeout or 5xx after the send): the state becomes `unknown` and there is **never a blind retry**. The next sync or an explicit "Check status" does a GET: if the status changed and `lastChangedByUserId` is the integration user → `confirmed`; if it is still `requested` → `failed`, and a retry is offered with the same check.
- **Reconciliation:** the sync overwrites status from BambooHR. A decision done directly in BambooHR → pending rows drop out and open ledger rows become `superseded`. Modified requests (`updated` newer than the notification) → one "request updated" email per version. Cancelled → removed from pending, and decisions are blocked.
- **Notifications:** a post-sync stage queues one notification per eligible approver per request version. The processor reuses the merchandise notification pattern (2-min job, retries, `get_transport()`). The link is `{portal_base_url}/leave?tab=approvals&request={uuid}` and carries no token. No approver → an operational audit event plus an internal email to the runtime-config `DEFAULT_NOTIFICATION_EMAILS`.
- **UI:**
  - "Pending approvals" tab in `apps/web/components/LeaveView.tsx`, shown only when the flag is on and `/me` reports the approver capability;
  - columns: employee, type, dates, duration, status;
  - Approve/Reject → confirmation dialog (optional note) → success or error toast;
  - handled rows are disabled with an "Already handled in BambooHR" message;
  - read-only during View-As.

```mermaid
flowchart LR
  S[30-min PROD sync: requested + next-year window] --> E{eligible & routable?}
  E -- no --> O[ops audit / internal email]
  E -- yes --> N[queue 1 email per approver per version]
  N --> L[customer signs in → /leave approvals]
  L --> A{can_decide_leave + not View-As}
  A --> G[GET request live]
  G -- not requested --> H[already handled]
  G -- requested --> P[POST approvals/denials bypass=true]
  P --> C[GET confirm → ledger confirmed + audit]
  P -. timeout .-> U[unknown → reconcile by GET, never blind retry]
```

---

## 4. Dependencies
| # | Dependency | Type |
|---|---|---|
| D1 | BambooHR integration user has approve + **bypass** authority for every Front of House time-off policy | **Blocking for CP-03 Prod enablement only** (all development and mock testing can proceed) |
| D2 | Non-production write test: a BambooHR sandbox, **or** named test employees and requests agreed with HR in the shared tenant, used only with the write-back flag on in one environment for the test window | **Blocking for CP-03 real-API acceptance** |
| D3 | Temporary own-IP SQL firewall rule (or browser sign-in) to read `sync_runs` | Non-blocking (proxy evidence is in hand) |
| D4 | Confirm the BambooHR Department value spelling, `Dijital Team` | Non-blocking (validated at CP-02 activation step 4) |
| D5 | CI on `develop` (memory: broken at v2.26.0) must be green, or an explicit one-time exception | Non-blocking for development, gating for release |
| D6 | Repository ownership migration: not executed here (see §5) | Non-blocking |

---

## 5. Parallel workstreams and ownership
- **Master session** (this repo root, `develop`) owns and alone edits:
  - Alembic migrations (one linear chain, revision IDs pre-allocated: `A1` = department + Super Admin role/permission, `B1` = leave columns + ledger tables + `leave.approve`, with `down_revision = A1`);
  - `models/rbac.py`;
  - `core/config.py`;
  - `VERSION` and release docs (`ENVIRONMENT_RELEASES.md`, the investigation doc).
  - It merges A first, then rebases B.
- **Workstream A**:
  - worktree `.worktrees/cp-a`, branch `feature/cp-01-02-sync-boh`, inside the canonical root as the memory rule requires;
  - API on :8011, web on :3011, `DATABASE_URL=sqlite:///./cp-a.db`;
  - **no `.env` copy**; test settings only;
  - owns `services/scheduler.py`, `services/sync/lock.py`, `services/employee_eligibility.py`, `services/scope.py`, `repositories/employees.py`, `repositories/leave_reads.py`, the department mapping in `source.py` and `stages.py`, `api/v1/{me,data_explorer}.py` and the admin employee filters.
- **Workstream B**:
  - worktree `.worktrees/cp-b`, branch `feature/cp-03-leave-approval`;
  - :8012 and :3012, `cp-b.db`;
  - owns the new `services/leave_approval.py`, `models/leave_approval.py`, `repositories/leave_approvals.py`, `services/notifications/leave_approval_notifications.py`, the new methods in `integrations/bamboo/client.py`, the time-off fetch in `source.py`, the new stage in `stages.py` + `orchestrator.py`, `api/v1/leave.py`, `schemas/leave.py`, `apps/web/components/LeaveView.tsx`, `app/leave/page.tsx` and the web API client.
- **Shared files touched by both**: `source.py` and `stages.py` (different functions), `client.py` (A: `_request_with_retry`; B: new methods). B rebases onto A after A merges.
- **Interfaces frozen before work starts** (master commits the stubs to `develop` first):
  - `is_back_of_house(dept) -> bool`, `back_of_house_employee_ids(db) -> set[UUID]`, `can_view_back_of_house(perms) -> bool`;
  - `BambooHRClient.get_time_off_request(id)`, `.approve_time_off_request(id, *, note, bypass)`, `.deny_time_off_request(id, *, note, bypass)`;
  - config field names (§3);
  - migration revision IDs.
  - B calls the eligibility helper and never re-implements it.
- **Mock-safe CP-03 work** (everything except D1/D2 evidence): the ledger, authority rules, endpoints, state machine (including the ambiguous-failure path), sync stage, notifications against the console/null transport, UI, Help and every security test. These use an `httpx.MockTransport` that matches the documented schemas. Real-API evidence is needed only for acceptance.
- **Repository ownership migration:**
  - The only coupling is the `origin` URL, GitHub CI secrets, branch protection and open PRs.
  - Worktrees share one `.git`, so a single `git remote set-url` covers both.
  - Push both feature branches and tag the baseline (`pre-migration-<date>`) before any migration.
  - Re-verify CI and branch protection on the new owner before the next merge.
  - Development does not need to wait.

---

## 6. File-level checklist
**A — CP-01** (`apps/api/app/…`):
- `core/config.py` (2 cron settings);
- `services/scheduler.py` (trigger from settings, validation fallback, log text);
- `services/sync/lock.py` (token ownership, heartbeat, `STALE_AFTER` 60);
- `services/sync/orchestrator.py` (heartbeat call between stages);
- `integrations/bamboo/client.py` (`Retry-After`);
- tests: `tests/test_scheduler*.py`, `tests/test_sync_lock*.py`, client retry test.

**A — CP-02:**
- migration A1;
- `models/employee.py`, `models/rbac.py` (`PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW`, `ROLE_PORTAL_SUPER_ADMINISTRATOR`, `ROLE_PERMISSIONS`);
- `services/permissions.py`;
- `core/protected_admin.py` (owner always keeps Super Admin);
- `integrations/bamboo/source.py`, `services/sync/stages.py` (department);
- `services/employee_eligibility.py` (new);
- `services/scope.py`;
- `repositories/employees.py`, `repositories/leave_reads.py`;
- `api/v1/me.py`, `api/v1/data_explorer.py`, admin employee endpoints in `api/v1/admin.py`;
- `services/impersonation.py`;
- web role labels in the Management roles panel;
- Help: access/management articles, keywords, What's New, assistant tests.

**B — CP-03:**
- migration B1;
- `models/leave.py` (+4 columns), `models/leave_approval.py`, `repositories/leave_approvals.py`;
- `integrations/bamboo/client.py` (3 methods), `integrations/bamboo/source.py` (requested + next-year fetch and the new fields);
- `services/sync/stages.py` (`leave_approval_reconcile_and_notify_stage`, LIVE only), `services/sync/orchestrator.py`;
- `services/leave_approval.py` (authority, decision state machine);
- `services/notifications/leave_approval_notifications.py`, `services/scheduler.py` (register processor, flag-gated);
- `services/mail/transport.py` (template render only);
- `api/v1/leave.py` (`GET /leave/pending-approvals`, `POST /leave/requests/{id}/decision`, `POST …/check-status`), `schemas/leave.py`;
- `api/v1/me.py` (`can_approve_leave`), `api/v1/public_config.py` (UI flag);
- web: `components/LeaveView.tsx`, `app/leave/page.tsx`, `lib` API client, Vitest tests;
- Help: leave article, tour step, What's New.

**Master:** `VERSION` → 2.28.0 (MINOR: new backward-compatible features; CP-01 alone would be PATCH), `docs/releases/ENVIRONMENT_RELEASES.md`, investigation doc rewrite.

---

## 7. Revised estimate (engineering effort, separate from waiting)
| Item | Eng. days | vs target | Reason for deviation |
|---|---|---|---|
| CP-01 | **1** | 0.5–1 ✓ | Includes the lock-ownership defect fix and its tests |
| CP-02 | **2.5–3** | 1–2 ✗ (+1) | Super Admin role and permission, the protected-owner rule, and filters on the admin paths (admins now lose Back of House visibility); flag-gated activation |
| CP-03 | **6–7** | 4–7 ✓ | Client 0.5 · schema/ledger 0.5 · sync/future window/reconcile 1 · authority + endpoints + state machine 1.5 · notifications 1 · UI 1 · Help/security tests 1 |
| Integration + release | **1.5–2** | 1–2 ✓ | 3-env promotion, 2 migrations with pre-migration copies, independent version checks |
| **Total** | **11–13** | | |

Elapsed time with A and B in parallel: about **6–8 working days of engineering**. Waiting time on top:
- D1/D2 BambooHR answers (unknown, start now);
- a 1-day PROD 30-minute observation window;
- 1 sync cycle for CP-02 activation;
- UAT sign-off.

CP-01 and CP-02 can be in PROD within week 1. CP-03 can be code-complete in week 2, and goes live once D1/D2 are met.

---

## 8. Acceptance criteria and release sequence
**CP-01**
- Settings produce the expected cron; an invalid value falls back with a warning.
- A held lock cannot be released by a non-holder token (test), and stale reclaim works.
- PROD: ≥ 12 consecutive `sync_runs` about 30 min apart, all SUCCESS, median ≤ 10 min and every run ≤ 25 min (warning > 20 min; reconciled with the ~21 min observed outlier, see `docs/releases/v2.28.0_RELEASE_PLAN.md`), no overlapping RUNNING rows, no 429 storm in logs.
- UAT stays 6-hourly.
- Balance, TOIL, assignment and derived-access counts are unchanged versus the previous run.

**CP-02**
- After activation, a customer, Diji CS, Org-wide Viewer, derived Business Partner/Client Manager and an ordinary Portal Administrator see zero Back of House staff across staff/leave/me/data explorer/admin pickers/View-As.
- Direct `GET /staff/{bohId}`, `/photo`, `/leave-*` → 404.
- The Super Admin sees them.
- A department change flips visibility after the next sync.
- NULL department is hidden once the flag is on.
- No row is deleted.

**CP-03**
- With flags off: no emails, no endpoints, no tab.
- One email per approver per request version across repeated syncs.
- Client A user → client B request = 404 with no BambooHR call. Back of House request = 404. Business Partner/Org-wide/Diji CS = 403. View-As = 403.
- Concurrent decisions: one 200, one 409.
- Handled in BambooHR first → "already handled", no POST.
- Timeout → `unknown`, then resolved by GET with no second POST.
- Cancelled and modified requests handled as designed.
- Future-year requested leave appears.
- **Real evidence:** one approval and one rejection on agreed test requests, confirmed in the BambooHR UI and by GET (mocks alone are not acceptance).

**Release:**
1. Merge A → `develop`.
2. DEV deploy: migration A1 rehearsed and applied, sync left paused, temporary 30-min settings for verification.
3. UAT (A1, verify, activate the CP-02 flag after the validation sync).
4. PROD (pre-migration copy → A1 → deploy → validation sync → CP-02 flag on → set the PROD 30-minute settings → 24 h observation).
5. Merge B → DEV and UAT with all flags off. Turn flags on in one environment only for the D2 test window, then promote the same commit to PROD with flags off. Turn the flags on after D1 is confirmed.
6. Same artifact and checksum for DEV → UAT → PROD.
7. Record each step in `ENVIRONMENT_RELEASES.md`.

---

## 9. Final decisions
| ID | Decision | Next action |
|---|---|---|
| CP-01 | **GO** | Optional D3 read of the exact `sync_runs` durations; start Workstream A |
| CP-02 | **GO** | Start Workstream A (decisions settled: Super Admin only) |
| CP-03 | **CONDITIONAL GO**: development and mock testing GO now; Prod enablement waits on **D1** (bypass authority) and real-API acceptance waits on **D2** | Ask the BambooHR admin to confirm the integration user's approve and bypass rights for Front of House policies and to agree test employees and requests (or a sandbox); start Workstream B with mocks |

---

## 10. Final confirmed requirements (development authorisation 2026-12-10). These supersede earlier sections where they conflict.

### Execution mode
Local development only: worktrees, local commits, isolated SQLite DBs, mocks, local browser checks.

**Not authorised:** push, PR, merge into shared branches, Azure, cloud DB, deploy, live BambooHR, real email.

**Step 0:**
- re-verify `git status`, branches, worktrees, HEAD, Alembic head and any changes since `58a0244`;
- read `AGENTS.md`, `CONTRIBUTING.md`, `docs/help/AUTHORING.md`, `docs/releases/RELEASING.md` and the web `AGENTS.md`/`CLAUDE.md`;
- record the test-failure baseline (backend `pytest`, web `vitest`) **before** any change.

**Step 1:** rewrite `docs/plans/CP_PRIORITY_REQUIREMENTS_INVESTIGATION.md` with sections 1–10 of this plan.

### Terminology
"**Team Member Leave Approval**" everywhere: UI tab "Leave Approvals", email, Help, What's New, docs and tests. Never "Customer Leave Approval".

### Additions and changes
**CP-01 lock:**
- tokens, owner-checked release, owner-checked heartbeat (`UPDATE … WHERE locked_by=token`);
- **fencing:** the orchestrator checks it still owns the lock before its final commit, otherwise it rolls back and logs;
- `STALE_AFTER` stays 60 min for `bamboo_sync` (above the ~21 min observed maximum);
- the heartbeat runs every stage, so live runs never go stale;
- manual and scheduled runs share the lock;
- the HubSpot and Entra locks keep their behaviour;
- the `Retry-After` handling applies to GETs only; POST approvals/denials **never** go through the retry loop (`_request_once`).

**CP-02:**
- the Super Admin gets Back of House visibility **and** global Front of House `leave.approve`;
- the protected owner cannot lose the role (extend `core/protected_admin.py` guards);
- View-As uses the target's permissions, so the Super Admin's Back of House visibility is not carried over;
- enforcement also covers dashboard employee metrics, calendar employee data, exports and Effective Access;
- missing department is never treated as Front of House (fail-closed when the flag is on; also excluded from approval eligibility even when the flag is off).

**CP-03 authority:**
- `leave.approve` is held by the Super Admin (global, any client, no assignment needed) and derived from relationships for CLIENT_USER, CLIENT_MANAGER (wide or team) and derived CM;
- ordinary Portal Admin, Diji CS, Business Partner, Org-wide Viewer = no;
- View-As = none for anyone;
- Back of House requests are never actionable, even for the Super Admin.

**CP-03 decision sequence:**
- the client posts the `request_version` (BambooHR `updated` + dates/amount hash) it reviewed;
- if the version differs, return 409 `request_changed` with fresh data, and the UI makes the user review again;
- before the POST, check `actions.approve`/`bypass` from the live GET; if missing, return "integration not authorised" (no POST);
- a sync never overwrites a row whose stored `bamboo_updated_at` is newer than the fetched one;
- the decision ledger uses a partial-unique "active" constraint emulated cross-dialect: `active_key` column = request id while submitting/unknown, else NULL; unique index (SQLite and SQL Server both allow multiple NULLs with a filtered index; use a migration branch per dialect).

**Shared-tenant test guard:**
- `BAMBOO_LEAVE_WRITEBACK_TEST_REQUEST_IDS` (comma list);
- when non-empty, the server refuses writes for any other ID;
- required whenever `ENVIRONMENT != prod`, so non-prod write-back with an empty list = refused.

**Notifications:**
- the flag blocks both queueing and the delivery of queued rows;
- on first activation, the existing pending requests are recorded as a `baseline` (not emailed), so there is no flood;
- recipient and request are revalidated just before sending;
- the Super Admin is never emailed per request;
- an unroutable request = an operational audit event plus at most one internal digest per sync run;
- subject "Customer Portal — Team Member Leave Approval Required";
- sender: the existing configured `MAIL_FROM` (verify, do not change);
- the deep link is preserved through sign-in (reuse the existing return-to handling and verify it).

**UI (existing design system):**
- Leave Approvals tab with a pending-count badge (default view = Pending);
- summary chips Pending/Approved/Rejected, which also act as filters, over a defined period (last 90 days for history), scoped to the user;
- table with photo, name, client (when authorised), type, start, end, duration (existing unit rules), submitted, status, and Review/View action;
- search, type/status/date filters and a client filter (Super Admin and multi-client users), reset button;
- server-side pagination, 10 per page, page numbers and record count;
- right-hand review drawer on desktop, full-screen panel on mobile;
- Approve/Reject confirm dialog showing name, dates, duration, the decision, "This will update BambooHR", and an optional comment;
- statuses: Pending approval / Processing / Approved / Rejected / Cancelled / Confirmation pending / Submission failed;
- history shows the actor and the source (Portal vs BambooHR, from the ledger or `lastChangedByUserId`);
- Dashboard tile "Leave approvals awaiting your attention" and a Leave nav badge;
- everything hidden during View-As;
- light/dark, keyboard and a11y checks.

**Endpoints:**
- `GET /leave/approvals` (filters, page, summary counts);
- `GET /leave/approvals/{id}`;
- `POST /leave/approvals/{id}/decision`;
- `POST /leave/approvals/{id}/check-status`;
- `GET /leave/approvals/count` (badge and dashboard);
- `/me.capabilities.can_approve_leave`.

**Flags:** `BACK_OF_HOUSE_EXCLUSION_ENABLED`, `LEAVE_APPROVAL_UI_ENABLED`, `LEAVE_APPROVAL_NOTIFICATIONS_ENABLED`, `BAMBOO_LEAVE_WRITEBACK_ENABLED` (all false by default) + `BAMBOO_LEAVE_WRITEBACK_TEST_REQUEST_IDS`.

### Execution
- Master = this session on `develop` (a local integration branch `integration/v2.28.0` for reconciliation, no push).
- Workstream A and Workstream B run as two forked sub-agents in worktrees `.worktrees/cp-a` and `.worktrees/cp-b`, with the ports and SQLite DBs above. No `.env` is copied; `scripts/help_safe.py isolate()` is used for anything that imports `app`.
- The master first commits the shared contracts and stubs on the integration branch: config fields, rbac constants, eligibility signatures, client method signatures, and migration A1/B1 skeletons with fixed revision IDs.
- Merge order: A → B into the integration branch, followed by:
  - full `pytest`, `vitest`, `tsc`, `eslint`, `ruff` and `next build`;
  - migration upgrade/downgrade on SQLite;
  - Playwright/browser screenshots with synthetic data (the 15 views listed in the brief).
- Final deliverable: the §25 consolidated completion report, with real command output only. The baseline failures are classified separately.

## Verification of this plan's evidence
Read-only commands used:
- `az sql db list/show`;
- `az monitor metrics list` (`app_cpu_billed`, `cpu_percent`);
- `az webapp config appsettings list` (names and 3 scheduler flags only);
- `az webapp log download` (DEV);
- `az resource show` (Logic App trigger);
- repository reads.

Downloaded logs are in the session scratchpad only.

## 11. Final clarifications (development authorisation, 2026-12-10)
1. The Customer Portal is an **additional, optional** Team Member Leave Approval channel. The native BambooHR approval workflow is not replaced, disabled or modified; existing approvers keep approving in BambooHR.
2. A successful portal approval or rejection must produce the final BambooHR outcome (`bypass=true`).
3. The Portal Super Administrator has global approve/reject authority for every eligible Front of House team member regardless of client assignment. Back of House leave is never actionable.
4. Notification enablement is independent of approval authority and of write-back enablement.
5. Sync lock fencing: ownership is validated by token at every heartbeat and atomically at the final commit (same transaction as the data), so a stale worker cannot commit after losing ownership.
6. A BambooHR decision is never attributed to a portal user solely because the integration account is the last actor; attribution requires a matching portal decision ledger row.
7. View-As stays read-only: no approval actions or actionable indicators; read-only visibility follows the target's effective permissions.
8. Retry applies to safe reads, including the read-only `POST /reports/custom`; approval/denial POSTs are never retried.
9. Pushes, PRs, shared-branch merges, Azure, cloud DB, deployments, live BambooHR writes and external email remain subject to explicit authorisation.

### 11a. Addendum: ambiguous write outcomes (v2.28.0 remediation R2)
- **Outcome is not attribution.** The ledger records "the request reached the decision's final status" (`state = confirmed`) separately from "the portal user caused it" (`actor_attribution`). Attribution is `portal` only when BambooHR answered our own POST with a definitive 2xx, or when the live request's manager note carries that ledger row's unique reference `Ref CP-<12 hex>` (12 hex characters of the row's random correlation id; written only by our POST). The employee-visible note reads, e.g., "Approved in the Customer Portal by Jane Doe (Acme Corp). <optional comment> Ref CP-0F1E2D3C4B5A" and carries no internal role, user, request or employee identifier. Otherwise a matching final status is `confirmed` with attribution `unconfirmed`, shown as "Decided in BambooHR · actor unconfirmed". `lastChangedByUserId` is never used.
- **Reconciliation policy.** An `unknown` row keeps the in-flight key, so no new portal submission is possible. It becomes `confirmed` or `superseded` as soon as any read shows a final status. It becomes `failed` (allowing a fresh, re-reviewed attempt) only when all of these are true: at least 30 minutes since the decision; at least 3 reads at least 5 minutes apart still showed `requested`; at least one of those reads came from a later BambooHR sync run; and every counted read saw the same request version (`updated` and reviewed fields unchanged; a change restarts the count). One immediate GET after an ambiguous write never unblocks a resubmission. With the 6-hourly sync this can keep a request "confirmation pending" for up to the next sync run; it can always still be decided natively in BambooHR. Implemented in `apps/api/app/services/leave_approval.py` (module docstring and `UNKNOWN_*` constants).
- A write response is only treated as definitive success on 2xx; any other non-error status is an unknown outcome.

## 12. Production sync runtime evidence (2026-12-11)

Assessment written during v2.29.0 Workstream B. No Production system was queried or changed for it.

- **What the repository records.** Only proxy evidence (§"Sync durations" above): per-minute Azure SQL `cpu_percent` for 12 slots per environment (2026-12-07 to 12-10) suggested write activity ending **4–6 min** after the slot, with one Production outlier of **~21 min** (2026-12-10 00:00). `ENVIRONMENT_RELEASES.md` records no measured `sync_runs` durations.
- **New evidence (owner-reported).** A Production Management → Data Synchronisation screenshot shows recent **successful runs of about 2 minutes**. That is shorter than the CPU-window estimate, which is expected: the CPU proxy counted the whole activity window (including surrounding sweeps and auto-resume), not the `started_at`→`completed_at` span the portal shows.
- **Limits.** The screenshot is a **sample of the most recent rows, not the full history**. It does not show the median, the maximum, or whether the ~21 min outlier was a real run duration, so it neither confirms nor rules out that outlier.
- **Margin.** At ~2 min, a run uses about 7 % of the 30-minute Production cadence (~28 min headroom) and stays far under the **25-minute per-run ceiling** and the 20-minute warning in `docs/releases/v2.28.0_RELEASE_PLAN.md`. Even the ~21 min outlier would still pass that ceiling with ≥ 5 min before the next slot; the 60-minute stale-lock threshold for `bamboo_sync` is unaffected.
- **What is still needed for exact statistics.** An authorised, read-only query of `sync_runs` (for example the last 100 Production rows: median, p95, max of `DATEDIFF(second, started_at, completed_at)` by `source`/`mode`), run with `sqlcmd --authentication-method ActiveDirectoryAzCli` under a temporary own-IP firewall rule removed straight after, or read from the signed-in Data Synchronisation history. Until then the release-plan thresholds stand unchanged.
- **v2.29.0 aid.** The new Data Synchronisation overview shows the last duration, last outcome, running state and a delayed warning (a due slot with no scheduled run after a 15-minute grace), so an operator can spot an overrun without a database query.
