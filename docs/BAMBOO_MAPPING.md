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
| Employee id | `id` |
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
| Preferred name | `1358` |
| Client name (legacy flattened field, superseded - see below) | `4561` |
| Public holiday calendar | `4562` |
| Manager name | `4589` |
| Manager email | `4590` |
| Work pattern | `4591` |

## Client Details table field aliases (per-row, table alias `customWorkPattern`)

| Field | Alias | Notes |
|---|---|---|
| Row id | `id` | Used to build the idempotent assignment source key |
| Client name | `customClientName` | Rejects the row if blank |
| Manager email | `customManagerEmail` | Informational only - see Authorization boundary below |
| Work pattern / hours | `customAustralianWorkingDaysandHours` | Table-specific field id namespace, distinct from the employee-profile field IDs above |

This table is the **current, authoritative** client source (supersedes the
older flattened-report `4561` field, which missed employees whose
Department was "Internal Bench" but who had a real Client Details row -
the "Frozen IT" gap in the legacy system). A multi-client employee
naturally contributes one row per client; an employee with zero rows
contributes none.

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
- Manager name/email from the Client Details table are stored as plain
  informational fields on the `employees` row (`manager_name`,
  `manager_email` - added by migration `d6af09e342e6`). This is data, not
  a grant: it creates no `UserClientAssignment` and confers no Client
  Manager access on anyone. An admin must still explicitly grant that
  relationship through the existing Gate 5 admin flow.
- `supervisorEId` (a per-employee, extra-API-call lookup) is **not**
  fetched by this run - the legacy system itself never wired it into its
  bulk sync either (kept dry-run/test-only there, for the same API-load
  reason). No "Diji BP candidate" record is created by this sync.
  Recorded as a deferred gap below, matching the legacy system's own
  current scope rather than expanding it.

## Deferred / known gaps

- `supervisorEId`-derived Diji BP candidate proposals: not implemented this run (see above).
- Leave (US) balance field group (parent `4608`): not synced - no evidence this tenant uses it.
- BambooHR API rate-limit (429) handling beyond generic retry: the client retries 429/5xx with exponential backoff (same policy as any other transient failure), but there is no separate `Retry-After`-aware pacing for a very large tenant - acceptable at this tenant's current employee count, worth revisiting if the org grows substantially.
