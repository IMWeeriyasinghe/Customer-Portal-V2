# BambooHR Integration Mapping (sanitized)

This is the sanitized legacy-to-new mapping record for the Gate 3 live
BambooHR read-only synchronization. It documents field names, endpoint
paths, and business rules only - it never contains a credential value.
The only two secrets this integration needs (`BAMBOO_COMPANY_DOMAIN`,
`BAMBOO_API_KEY`) live in `apps/api/.env`, which is gitignored and must
never be committed.

## Source

Legacy reference (read-only, Dataverse-bound, not reused):
`C:\Projects\Diji Projects\Customer Portal\bamboo-leave-balance-parity-py-project-dev`

New implementation:
- `apps/api/app/integrations/bamboo/client.py` - BambooHR HTTP client (httpx, re-implemented, not copied)
- `apps/api/app/integrations/bamboo/normalize.py` - field alias/label/id resolution
- `apps/api/app/integrations/bamboo/upsert_rules.py` - safe client-resolution priority, blank-never-overwrites rule
- `apps/api/app/integrations/bamboo/source.py` - fetch-and-normalize glue (builds a `SyncInput`)
- `apps/api/scripts/live_bamboo_sync.py` - CLI runner (`--check` / `--dry-run` / `--live`)

## Authentication

HTTP Basic auth: the API key as the username, the literal string `"x"` as
the password. No OAuth, no client secret. Base URL:
`https://{BAMBOO_COMPANY_DOMAIN}.bamboohr.com/api/v1`. Requests explicitly
set `Accept: application/json` (BambooHR defaults to XML otherwise).

## Endpoints used (all read-only - GET or a read-only `/reports/custom` POST)

| Purpose | Endpoint | Notes |
|---|---|---|
| Trusted active/inactive status source | `GET /employees` | Cursor-paginated (`page[limit]`, `page[after]`) |
| Supporting directory (id seed for Client Details) | `GET /employees/directory` | Single call, active employees only |
| Employee detail fields | `POST /reports/custom?format=JSON` | Ad-hoc report defined by title+fields, no saved report ID |
| Client Details (current/authoritative client source) | `GET /employees/{id}/tables/customWorkPattern` | Per active employee; empty rows = no client assignment this run |
| Leave balances | `POST /reports/custom?format=JSON` | Same mechanism as employee detail, different field set |
| Leave types | `GET /meta/time_off/types` | Single call |
| Leave (time off) requests | `GET /time_off/requests?start=&end=` | Current calendar year, no pagination |

No BambooHR write/PUT/POST-mutating endpoint is ever called.

## Employee custom-report field IDs

| Field | Bamboo field ID |
|---|---|
| Employee id (BambooHR's own internal record id) | `id` |
| Company Employee Number (standard field, not a numeric custom field id) | `employeeNumber` |
| First name | `1` |
| Last name | `2` |
| Hire date | `3` |
| Department | `4` |
| Date of birth | `6` |
| Mobile phone | `13` |
| Work email | `15` |
| Job title | `17` |
| Location | `18` |
| Status | `387` |
| Client name (legacy flattened field, superseded - see below) | `4561` |

**Preferred name - source corrected (2026-09)**: custom-report field
`1358` was previously listed here as "Preferred name" and requested via
the "Portal Employee Sync" report. Live-verified against this tenant:
`POST /reports/custom` returns field `1358` **blank for 100% of employees
(0/500)** - it is the wrong / non-functional id for Preferred Name in
this tenant (same class of tenant-config mismatch as `4562/4589/4590/4591`
below). The real, populated Preferred Name is `preferredName` on
`GET /employees/directory` (~82% of active employees have one; ~143 differ
from the legal first name) - the directory call the sync already makes
for `photoUrl`. `app/integrations/bamboo/source.py` now reads
`preferredName` from the directory row (falling back to the List
Employees row), stores it on `employees.preferred_name`, and feeds it
into `app/services/display_name.py::resolve_display_name` as the
first-precedence tier. `1358` is no longer in `EMPLOYEE_REPORT_FIELDS`.
(`GET /employees/directory` also exposes `pronouns`, deliberately not
consumed.)

**Preferred name - resolver rule (2026-09, duplicate-surname correction)**:
`resolve_display_name` treats `preferredName` as a first-name substitute.
After trim + internal-whitespace collapse, and comparing case-insensitively
with exact (non-fuzzy) equality:
- two-or-more parts -> used verbatim, legal surname NOT appended
  ("Maddie Weeriyasinghe" stays "Maddie Weeriyasinghe");
- one part **equal to the legal last name** ("Afra"/"Afra") -> it is just
  the surname, not a nickname: render the normal legal order
  "legal first + legal last" ("Mohamed Afra"). Never "Afra Afra", never the
  reversed "Afra Mohamed";
- one part **different from the legal last name** ("Maddie") -> "Preferred
  + legal last" ("Maddie Weeriyasinghe");
- one part with no legal last name, or blank/whitespace-only -> falls
  through to legal first + last, then the existing `display_name` -> work
  email -> "Unnamed employee" (UI only) fallbacks.
This is resolver logic only - the `employees.preferred_name` column and its
migration (`b1c2d3e4f5a6` -> `c5e7f9a1b3d5`) are unchanged. Stored
`display_name` values are recalculated by the next normal BambooHR sync.

**Corrected (UAT BambooHR mapping fix)**: `4562`, `4588`, `4589`, `4590`,
`4591` were previously listed here and requested via the "Portal Employee
Sync" custom report - this was wrong. Those ids are **Client Details
TABLE column ids** (from `GET /v1/meta/tables` for the `customWorkPattern`
table), not valid custom-report field ids, confirmed against this
tenant's own live `GET /v1/meta/tables` response and the legacy sync's
own proven mapping (`bamboo-leave-balance-parity-py-project-dev/docs/
BambooHR_Client_Details_API_Discovery.md`). Requesting them via the
custom report silently returned nothing, which is exactly why
`employees.manager_name`/`manager_email`/`work_pattern`/
`public_holiday_calendar` were **always empty for all 489 real employees**
(confirmed by direct query against `data/dev-live.db` before this fix).
See the Client Details table below for where these ids actually apply,
and `docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md` for the full correction.

**BambooHR internal Employee ID vs Company Employee Number (final
identifier decision)**: these are two distinct BambooHR identifiers for
the same person and must never be treated as interchangeable.
`bamboo_employee_id` (BambooHR's `id`) is the sole identity/lookup/match
key this platform uses everywhere - upserts, foreign keys, Reports To
resolution, everything. `employee_number` (BambooHR's `employeeNumber`
standard field) is a separate, human-facing company/payroll identifier,
persisted on `Employee.employee_number` purely for display/reference -
never used to look up, match, or deduplicate an employee anywhere in
this codebase. Confirmed distinct for a real person: BambooHR Employee
ID `366`, Employee Number `239`, same individual (Madushanka
Weeriyasinghe) - cited here only as the concrete evidence that
motivated this correction, never hard-coded into application logic.

## Client Details table field ids/aliases (per-row, table alias `customWorkPattern`)

Live-verified against this tenant's own `GET /v1/meta/tables` response
(source: legacy `BambooHR_Client_Details_API_Discovery.md`):

| Field | Bamboo field id | Alias | Notes |
|---|---|---|---|
| Row id | - | `id` | Used to build the idempotent assignment source key |
| Client name | `4561` | `customClientName` | Rejects the row if blank |
| Client Manager name | `4562` | `customAustralianWorkingDaysandHours` | Confirmed tenant-side alias/label mismatch (the alias name is misleading - this field is genuinely the Client Manager's name, not work-pattern data) - ported as-is from the proven legacy mapping, not a bug in this codebase |
| Client Manager phone | `4588` | `customManagerPhoneNumber` | |
| Client Manager email | `4589` | `customManagerEmail` | Per-client-engagement - see Authorization boundary below |
| Work pattern | `4590` | `customWorkPattern1` | Per-client-engagement, stored on `employee_client_assignments`, mirrored onto `employees.work_pattern` from the employee's primary assignment for display convenience |
| Public holiday calendar | `4591` | `customPublicHolidayCalendar` | Same as above |

This table is the **current, authoritative** client source (supersedes the
older flattened-report `4561` field, which missed employees whose
Department was "Internal Bench" but who had a real Client Details row -
the "Frozen IT" gap in the legacy system). A multi-client employee
naturally contributes one row per client; an employee with zero rows
contributes none. **Client Manager identity is per-client-engagement, not
employee-level** - a single employee with two current clients can (and,
per legacy-verified evidence, does) have two different Client Managers,
one per assignment row.

## Reports To / Diji BP identity (per-employee, two-step resolution)

Confirmed live against this tenant (legacy `app/sync_employees.py`'s own
proven investigation): the bulk `/employees/directory` and per-employee
Client Details/jobInfo endpoints only ever return the supervisor's
display **name** as free text - never a stable id. A stable numeric
supervisor id is only returned by the single-employee endpoint when
explicitly requested:

```
GET /employees/{id}?fields=supervisorEId          -> {"supervisorEId": "437", ...}
GET /employees/{supervisorEId}?fields=displayName,workEmail
                                                    -> {"displayName": "...", "workEmail": "..."}
```

This is now implemented (`app/integrations/bamboo/source.py`'s
`_safe_fetch_supervisor_eid`/`_safe_fetch_supervisor_identity`, bounded
concurrency, one extra pair of per-employee calls) and populates
`employees.manager_bamboo_id`/`manager_name`/`manager_email` - these
columns are the Reports To / Diji BP identity, **never** the Client
Details Client Manager (a different, per-client-engagement concept - see
above). A missing `supervisorEId` or a supervisor with no resolvable
work email leaves these fields blank, never guessed, and never
overwrites a previously-resolved value with a blank one on a later run
where the lookup transiently fails.

## Leave balance field groups (parallel, structurally identical groups)

| Metric | Leave (parent `4535`) | TOIL (parent `4526`) |
|---|---|---|
| Time accrued | `.1` | `.1` |
| Policy | `.2` | `.2` |
| Available balance | `.3` | `.3` |
| Time taken | `.4` | `.4` |
| Time scheduled | `.5` | `.5` |
| Adjustments | `.6` | `.6` |
| Current balance | `.7` | `.7` |
| Effective date | `.8` | `.8` |

TOIL = Time Off In Lieu (banked overtime/comp time), modeled by BambooHR as
a second, independent field group parallel to ordinary Leave. Leave (US),
a third field group (parent `4608`) seen in the legacy code for
US-policy employees, is not synced by this integration - this tenant's
configuration shows no evidence it is in use (confirmed via `.env` field
list). Recorded as a deferred gap below.

Persisted on `leave_balance_snapshots` (v2.15.0, backlog #2): `.7` ->
`balance`, `.4` -> `used_year_to_date`, `.1` -> `time_accrued`, `.3` ->
`available_balance`, `.5` -> `time_scheduled`, `.6` -> `adjustments`, `.8`
-> `balance_effective_date`. Each value is stored verbatim in the leave
type's own unit (hours in this tenant); a blank source value is stored as
NULL (never 0), and a same-day re-sync mirrors the latest source read
exactly, so a value BambooHR stops supplying is cleared rather than shown
as current. `.2` (Policy) is not persisted. Adjustments is persisted for
reconciliation only and is not exposed by the API or shown in the UI.
No hours-to-days conversion is ever applied anywhere (no authoritative
per-employee hours-per-day exists - `4590` Work pattern is free text).

Leave type natural keys used for the balance snapshot's `leave_type_id`:
`88` (Leave) and `86` (TOIL) - the same constants the legacy system used,
matched against the real `id` values returned by `GET /meta/time_off/types`
in this tenant.

## Safe client-resolution priority

Ported as `resolve_client_name()` (`apps/api/app/integrations/bamboo/upsert_rules.py`),
applied once per Client Details row (explicit) and once per employee with
zero rows (fallback):

1. Explicit client name from the Client Details row - always wins when present (one assignment per row, multi-client supported).
2. If no rows: Department, only when it exactly matches a known client name.
3. If no rows: Department normalizes to "Internal Bench"/"Bench" -> the configured bench default client ("Dijital Team").
4. Otherwise: **left unresolved** and reported in `unmatched_client_values` - never silently defaulted. This is the deliberate fix for the legacy "every blank client resolves to Dijital Team" production bug.

## Employment status rule

`GET /employees` (List Employees) is the sole trusted source: an employee
is "active" only when its `status` field case-insensitively equals
`"active"`. Anything else (Terminated, Leave of Absence, etc.) is treated
uniformly as inactive - no special-casing.

## Idempotent natural/source keys

| Entity | Key |
|---|---|
| Employee | Bamboo `employeeId` |
| Client | Normalized (lowercase, alphanumeric-only) client name |
| Employee-client assignment | `bamboohr:employee:{employeeId}:clientdetail:{client_detail_row_id}` (or `:deptfallback:{client_source_key}` for the Bench/department-fallback path) |
| Leave type | Bamboo `id` from `/meta/time_off/types` |
| Leave balance snapshot | (employee, leave type, as-of date) |
| Leave request | Bamboo request `id` |

## Blank-never-overwrites rule

`remove_empty_values()` (`apps/api/app/integrations/bamboo/upsert_rules.py`)
drops any `None` or whitespace-only string from an upsert payload before
it reaches a repository function, so a field missing from one BambooHR
source this run never erases a previously-synced valid value.

## Authorization boundary (BambooHR data never grants portal access)

- The sync writes only to `clients`, `employees`, `employee_client_assignments`,
  `leave_types`, `leave_balance_snapshots`, `leave_requests`, and `sync_runs`
  (`apps/api/app/services/sync/stages.py`). It never touches
  `user_client_assignments`, `manager_employee_assignments`,
  `employee_bp_assignments`, `portal_preassignments`, or `users.is_portal_admin`.
- Client Manager name/email/phone (from the Client Details table, per
  client engagement) are stored as plain informational fields on
  `employee_client_assignments` (added by the UAT BambooHR mapping
  correction migration). This is data, not a grant: it creates no
  `UserClientAssignment` and confers no Client Manager access on anyone.
  An admin must still explicitly grant that relationship through the
  existing Gate 5 admin flow.
- `supervisorEId` **is now fetched** (corrected this pass - see "Reports
  To / Diji BP identity" above) and resolves to `employees.manager_name`/
  `manager_email`/`manager_bamboo_id`. This is still data only, exactly
  like Client Manager above: it creates no `EmployeeBPAssignment` and
  confers no Diji BP access on anyone by itself. Whether a resolved
  Reports To identity should ever automatically become a live BP grant
  (vs. requiring an explicit admin-approved preassignment, matching the
  legacy system's own `requires_admin_approval: True` proposal design) is
  a genuine open question - see
  `docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md`'s open questions. This
  pass deliberately does **not** wire an automatic grant into
  `compute_scope()` - `FLOW.md:178`'s explicit rule ("must not silently
  grant access") is treated as still governing until the business owner
  confirms otherwise.

## Deferred / known gaps

- Live wiring of a resolved Reports To identity into an automatic BP
  grant (vs. admin-approved proposal only) - see above, genuinely a
  business decision, not a technical gap.
- Leave (US) balance field group (parent `4608`): not synced - no evidence this tenant uses it.
- BambooHR API rate-limit (429) handling beyond generic retry: the client retries 429/5xx with exponential backoff (same policy as any other transient failure), but there is no separate `Retry-After`-aware pacing for a very large tenant - acceptable at this tenant's current employee count, worth revisiting if the org grows substantially.
