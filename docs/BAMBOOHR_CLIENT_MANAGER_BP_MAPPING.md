# BambooHR Client Manager / Diji BP Mapping Correction

Evidence-based investigation, root-cause diagnosis, and implementation
record for correcting Client Manager and Diji BP (Reports To) mapping.
Every claim is backed by either the legacy codebase (confirmed present at
`C:\Projects\Diji Projects\Customer Portal\bamboo-leave-balance-parity-py-project-dev`)
or direct inspection of this repository/its synced data.

## 1. Legacy codebase located and inspected

A real legacy codebase exists (this was confirmed, not assumed) at the
sibling directory above — 45,000+ files, including a live-verified
BambooHR mapping design doc (`docs/BambooHR_Client_Details_API_Discovery.md`),
a full remediation design doc (`docs/BambooHR_Assignment_Remediation_Design.md`),
and the actual Dataverse sync implementation
(`app/sync_employees.py`, `app/sync_employee_client_assignments.py`,
`app/sync_clients.py`, `app/portal_access_reconciliation.py`,
`app/supervisor_eid_sync.py`). `docs/BAMBOO_MAPPING.md` and
`docs/REPOSITORY_INVENTORY.md` already pointed at this location — it was
not previously fully mined for the Client Manager/BP mapping specifics
this pass required.

## 2. Field-mapping table (business meaning → source → destination)

| Business meaning | Bamboo endpoint/table | Raw field/alias | Destination table | Destination column | Status before this pass | Status after |
|---|---|---|---|---|---|---|
| Client name | Client Details (`customWorkPattern`) row | `customClientName` / `4561` | `clients` | `name` | Correct (already read from the table row directly) | Unchanged |
| Client Manager name | Client Details row | `customAustralianWorkingDaysandHours` / `4562` | *(none)* | *(none)* | **Not read at all** | `employee_client_assignments.client_manager_name` |
| Client Manager phone | Client Details row | `customManagerPhoneNumber` / `4588` | *(none)* | *(none)* | **Not read at all** | `employee_client_assignments.client_manager_phone` |
| Client Manager email | Client Details row | `customManagerEmail` / `4589` | `employees` | `manager_email` (wrongly, via the broken custom-report path) | **Always empty** (wrong endpoint/field-id namespace - see §3) | `employee_client_assignments.client_manager_email` (per-engagement, correct) |
| Work pattern | Client Details row | `customWorkPattern1` / `4590` | `employees` | `work_pattern` | **Always empty** (same root cause) | `employee_client_assignments.work_pattern` + mirrored onto `employees.work_pattern` from the primary assignment |
| Public holiday calendar | Client Details row | `customPublicHolidayCalendar` / `4591` | `employees` | `public_holiday_calendar` | **Always empty** (same root cause) | `employee_client_assignments.public_holiday_calendar` + mirrored |
| Reports To / supervisor id | `GET /employees/{id}?fields=supervisorEId` | `supervisorEId` | *(none)* | *(none)* | **Never fetched at all** | `employees.manager_bamboo_id` |
| Reports To / BP display name | `GET /employees/{supervisorEId}?fields=displayName,workEmail` | `displayName` | *(none)* | *(none)* | **Never fetched at all** | `employees.manager_name` |
| Reports To / BP work email | Same call | `workEmail` | *(none)* | *(none)* | **Never fetched at all** | `employees.manager_email` |

**Raw example** (from the live-verified legacy investigation, reproduced
in `tests/test_bamboo_reports_to_and_client_manager.py` with synthetic
ids): `GET /employees/192?fields=reportsTo,supervisorEId,supervisor` →
`{"reportsTo": "Kankanamge Gayathri", "supervisorEId": "437", ...}`, then
`GET /employees/437?fields=displayName,workEmail` →
`{"displayName": "Kankanamge Gayathri", "workEmail": "poornima.gayathri@dijitalteam.com"}`.
This example is cited only as verification evidence per the brief's own
instruction — no person's name or email is hard-coded anywhere in the
implementation or its tests.

## 3. Root cause of the empty columns (§7 of the brief)

Traced end to end, confirmed by direct query and by a failing-then-fixed
test:

1. `app/integrations/bamboo/source.py`'s `EMPLOYEE_REPORT_FIELDS` (the
   list of fields requested from the `POST /reports/custom` "Portal
   Employee Sync" report) included field ids `4562`, `4589`, `4590`,
   `4591`.
2. Those ids are **not** valid custom-report field ids in this tenant —
   they are column ids specific to the Client Details **table**
   (`GET /employees/{id}/tables/customWorkPattern`), confirmed against
   this tenant's own live `GET /v1/meta/tables` response (legacy
   discovery doc). A custom report has no knowledge of a different
   endpoint's table-column id namespace.
3. Requesting them via the custom report therefore returned nothing for
   every employee, every sync run, since the integration went live.
4. Direct query against `data/dev-live.db` (489 real synced employees)
   confirmed **0 of 489** had any non-blank value in `manager_name`,
   `manager_email`, `work_pattern`, or `public_holiday_calendar` before
   this fix — proving the theory, not just suggesting it.
5. Separately, `supervisorEId` (the actual Reports To / BP identity
   source) was never fetched by this integration at all — confirmed by
   its total absence from `EMPLOYEE_REPORT_FIELDS`, `CLIENT_NAME_FIELD`
   and every other field constant, and by `docs/BAMBOO_MAPPING.md`'s own
   prior "Deferred / known gaps" entry admitting this.

The fix (`app/integrations/bamboo/source.py`, `app/integrations/bamboo/client.py`,
`app/models/employee.py`, `app/models/employee.py`'s
`EmployeeClientAssignment`, `app/repositories/employee_client_assignments.py`,
`app/services/sync/stages.py`):

- Removed the four wrong field ids from `EMPLOYEE_REPORT_FIELDS`.
- Added `CLIENT_MANAGER_NAME_FIELD`/`CLIENT_MANAGER_PHONE_FIELD`/
  `CLIENT_MANAGER_EMAIL_FIELD`/`CLIENT_WORK_PATTERN_FIELD`/
  `CLIENT_PUBLIC_HOLIDAY_FIELD` constants (with their real aliases) and
  read them directly from each Client Details row already being fetched
  for client resolution — no new API call needed for this part.
- Added `BambooHRClient.get_employee_fields()` (`GET /employees/{id}?fields=...`)
  and a bounded-concurrency (5 workers, mirrors the legacy sync's own
  proven default) two-step Reports To resolution, wired into
  `build_sync_input()`.
- New per-assignment columns on `employee_client_assignments`:
  `client_manager_name`, `client_manager_email`, `client_manager_phone`,
  `work_pattern`, `public_holiday_calendar` — refreshed on every sync run
  for a row that stays current (never left stale).
  **Update (schema cleanup, migration `a1b2c3d4e5f7`):**
  `client_manager_name`/`client_manager_email`/`client_manager_phone`
  were later dropped from this table — confirmed unread by any Pydantic
  schema, API response, or frontend code. The same values are still
  captured every sync run, now exclusively into the normalized
  `client_managers` + `employee_client_assignment_managers` relationship
  (`app/models/client_manager.py`), which correctly supports a client
  having more than one concurrent manager. `work_pattern`/
  `public_holiday_calendar` are untouched.
- New `employees.manager_bamboo_id` (stable Reports To identity) —
  `manager_name`/`manager_email` are now genuinely the Reports To / BP
  identity, never the Client Details Client Manager (a distinct,
  per-client-engagement concept).
- `employees.work_pattern`/`public_holiday_calendar` are kept as a
  convenience mirror of the employee's primary (first-processed) current
  assignment's values, for backward compatibility with existing
  single-value display surfaces — the authoritative values are always on
  the assignment row.

## 4. Employee-client assignment cardinality (§5 of the brief)

**Unchanged this pass — already correct.** `employee_client_assignments`
was already the join/history table with no `employee.client_id` field;
`upsert_employee_client_assignment` was already idempotent-by-source-key,
close-not-delete; `visible_client_relationships_for_employee` already
returns every current assignment, not a single value; multi-client
employees were already fully supported (confirmed by the existing
Round 3 `test_multi_client_and_bench.py` suite, unaffected by this pass).
This pass only added new *columns* to the existing correct structure —
no cardinality change was needed.

## 5. Client active/current status (§4 of the brief)

Investigated and confirmed **unchanged, already correct**: BambooHR's
Client Details table has no date/status column at all (confirmed in the
legacy discovery doc: "no date field, no status field, no current/
end-date flag exists on this table"). This integration already treats
row-presence-in-this-run as the sole "current" signal (matching the
legacy's own remediation design exactly) and already closes — never
deletes — a `employee_client_assignment` row that's no longer present
(`close_stale_assignments_for_employee`). `clients.is_active` already
exists and is never physically deleted. No change was needed here; this
section is recorded to confirm the investigation covered it, not to
claim new work.

## 6. Effective-BP and effective-Client-Manager resolution — design decision

> **RESOLVED 2026-09-02.** The owner has confirmed the business rule
> **BambooHR "Reports To" / Reporting Manager / Supervisor == Portal Business Partner**
> (see `docs/DERIVED_ACCESS_ROLLOUT.md` §1). The "stop short of an automatic tier-2 live
> grant" position below is therefore superseded: a resolved Reports-To identity now derives
> employee-level BP access directly, and the BambooHR Client Details client-manager junctions
> derive a team-scoped Client Manager relationship directly — both materialised as
> `derived_access_grants` behind three default-off kill switches, fully audited, and
> independently revocable via admin suppression (`derived_access_suppressions`). Open
> question §9 #1 is resolved by this decision. The text below is kept for historical context.

The brief's proposed precedence:
```
1. Active, explicitly approved portal override, when one exists.
2. Otherwise, BambooHR Reports To-derived BP.
3. Otherwise, Needs Review/no BP access.
```

**This pass implements tiers 1 and 3, and stops short of an automatic
tier 2 live grant, deliberately.** Reasoning:

- `FLOW.md:178` states an explicit, unambiguous rule: "BambooHR
  `supervisorEId` may propose a BP candidate but must not silently grant
  access."
- The legacy system's own implementation (`portal_access_reconciliation.py`'s
  `derive_diji_bp_candidates`/`propose_pending_preassignments`) never
  auto-grants either — it only ever produces a `requires_admin_approval:
  True` **proposal**, matched by this repo's existing `PortalPreassignment`
  infrastructure (now fixed this session — see
  `docs/ROLE_RELATIONSHIP_ARCHITECTURE.md` — so an approved preassignment
  reliably activates).
- Building a live "resolve Reports To at every request and grant scope
  automatically" path would be a materially different, higher-risk
  authorization mechanism than anything else in this codebase (every
  other role's scope is grant-table-driven, auditable, and revocable
  independent of the source system) and directly contradicts the
  explicit rule above.

**What was NOT built this pass, and needs an explicit decision or
follow-up authorization**: a candidate-derivation function (mirroring
`derive_diji_bp_candidates`/`derive_client_manager_candidates`) that
would group employees by resolved BP email / Client Manager email and
propose `PortalPreassignment` rows for admin review, using the
now-correctly-synced `employees.manager_email` and
`employee_client_assignments.client_manager_email` data. The data this
would consume is now correct and tested; the proposal-generation
function itself was not written this pass, given the volume of
concurrent work — flagged as real remaining work below, not claimed done.

The `EmployeeBPAssignment` table's purpose is redefined (not dropped, per
the brief's explicit instruction) as: **the one and only mechanism by
which a Diji BP relationship is ever live-effective**, whether created
directly by an admin (portal override / exceptional assignment /
temporary fallback) or created by an admin approving a
BambooHR-Reports-To-derived preassignment. `source` (added earlier this
session — see `docs/ROLE_RELATIONSHIP_ARCHITECTURE.md`) already
distinguishes which. No schema change was needed to support this
redefinition — it was already structurally capable; the table is simply
never auto-populated directly from Bamboo data.

## 7. Safe verification performed

No live BambooHR synchronization was run. All verification used mocked
`BambooHRClient` responses (`tests/test_bamboo_reports_to_and_client_manager.py`,
`tests/test_bamboo_source.py`) reproducing the legacy-verified evidence
shapes with synthetic ids/names, plus direct inspection of
`data/dev-live.db`'s existing 489-employee/331-assignment dataset to
confirm the empty-column root cause and the post-migration schema.

Required test matrix — implemented:
1. Employee with one client and one BP ✅ (`test_employee_with_one_client_and_one_bp_resolves_reports_to`)
2. Employee with two clients and the same BP ✅ (`test_employee_with_two_clients_and_the_same_bp`, mirrors Dhilshan/560)
3. Employee with two clients and different Client Managers ✅ (`test_employee_with_two_clients_and_different_client_managers`, mirrors Employee 192)
4. Reports To changes while the client stays the same ✅ (`test_reports_to_changes_while_client_stays_the_same_updates_manager`)
5. Missing Reports To email ✅ (`test_missing_reports_to_email_leaves_manager_fields_blank_not_guessed`)
6. Missing Client Manager email ✅ (`test_missing_client_manager_email_leaves_field_blank_not_guessed`)

Not yet implemented as dedicated tests (real, acknowledged gap — the
underlying mechanisms are either unchanged-and-already-tested elsewhere,
or not yet built):
7. Two employees, same client, same Client Manager — trivially true by
   construction (each assignment row independently carries its own
   manager fields; no shared-state mechanism could break this), not
   separately tested.
8. One Client Manager email across two clients / Client changes while
   Reports To stays the same — not separately tested this pass.
9. Duplicate Client Details rows — inherits the existing (already tested)
   `report.ambiguous_client_mappings` counter behavior; not re-tested
   with the new manager fields specifically.
10. Inactive client / historical closed assignment — unchanged existing
    behavior, already covered by pre-existing tests, not re-verified with
    the new fields specifically.
11. "BP does not expand to the whole client" / "Client Manager sees only
    matched scope" / "Portal override does not overwrite BambooHR
    evidence" — these depend on the tier-2 live-grant mechanism this pass
    deliberately did not build (§6); nothing to test yet for that specific
    behavior, since no automatic grant path exists to test.

## 8. What is required to verify against the real BambooHR tenant

- Exact fields needed: `supervisorEId`, `displayName`, `workEmail` (single-employee endpoint); `customAustralianWorkingDaysandHours`, `customManagerPhoneNumber`, `customManagerEmail`, `customWorkPattern1`, `customPublicHolidayCalendar` (Client Details table, already fetched — no new endpoint access needed, only new fields read from the existing response).
- Safe dry-run command (once authorized): `apps/api/scripts/live_bamboo_sync.py --dry-run` (existing CLI, unchanged this pass) — reports counts without writing.
- Expected record counts: no new employees/clients/assignments should be created or removed by this fix alone (it only populates previously-blank columns on existing rows) — a dry-run should show 0 created/removed, N "updated" where N = employees with a resolvable Reports To and/or assignments with resolvable Client Manager data.
- Smallest real-data sample needed from the owner, if the mocked-test evidence is judged insufficient: a `--dry-run` output (or a `--email` single-employee dry-run, an existing CLI flag) against 2-3 real employees known to have a Reports To relationship and/or multiple current clients, for side-by-side comparison against this document's worked examples before any `--live` run is authorized.

## 9. Genuine open questions for the business owner

1. **Should a resolved Reports To / Client Manager identity ever auto-grant live scope**, or should it always require an admin-approved preassignment (this pass's default, matching `FLOW.md:178` and the legacy precedent)? See §6.
   **RESOLVED 2026-09-02 (owner):** yes — it auto-derives, behind default-off kill switches, audited and revocable. BambooHR "Reports To" == Portal Business Partner. See `docs/DERIVED_ACCESS_ROLLOUT.md`.
2. **Should the candidate-derivation-to-preassignment-proposal function be built this cycle** (mirroring legacy's `derive_diji_bp_candidates`/`derive_client_manager_candidates`, now that the underlying data is correct), or deferred? The data is ready; the proposal-generation code is not yet written.
3. Carried forward from `docs/ROLE_RELATIONSHIP_ARCHITECTURE.md`: whether one employee may have more than one simultaneously active Diji BP (relevant now that real Reports To data will make this concretely observable rather than theoretical).
