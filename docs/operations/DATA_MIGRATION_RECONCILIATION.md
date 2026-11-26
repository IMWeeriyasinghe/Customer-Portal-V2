# Data Migration & Reconciliation

Status: a real, read-only reconciliation pass against the live BambooHR
tenant has now run twice into a separate local database
(`apps/api/data/dev-live.db`), proving idempotency and producing real
aggregate counts — see "Live BambooHR sync results" below and
`docs/integrations/bamboohr/BAMBOO_MAPPING.md` for the full sanitized field mapping. This is
**not** a Dataverse cutover reconciliation (no legacy Dataverse data has
been read or compared) — it is the BambooHR-source side of the mapping
below, validated against the real source system.

## Source → target mapping

| Legacy Dataverse source | New table | Key mapping |
|---|---|---|
| `ds_bambooemployeedirectory` | `employees` | `ds_employeeid` → `employees.bamboo_employee_id` (unique) |
| `ds_clientdirectory` | `clients` | `ds_clientname`/normalized → `clients.name`/`name_normalized`; a stable Bamboo/client source key → `clients.source_key` |
| Employee-client assignment (BambooHR "Client Details" per-employee table) | `employee_client_assignments` | Synthetic idempotent `source_key` (e.g. `clientdetail:{employee_id}:{client_source_key}`) — mirrors the legacy fix in `sync_employee_client_assignments.py` that reads Client Details directly per employee rather than a flattened report |
| `ds_leavetimeofftypes` | `leave_types` | Bamboo leave-type ID → `leave_types.bamboo_type_id` |
| `ds_leavebalancesnapshot` | `leave_balance_snapshots` | Keyed by (employee, leave_type, as_of_date) for idempotent re-sync |
| Time-off requests | `leave_requests` | Bamboo request ID → `leave_requests.bamboo_request_id` (unique) |
| Contact `ds_isportaladmin` | `users.is_portal_admin` | Boolean flag, not a separate role table (see FLOW.md §6 revision note) |
| `ds_clientuserassignment` | `user_client_assignments` | `assignment_type` enum (`CLIENT_USER`/`CLIENT_MANAGER`/`DIJI_CS`) replaces separate Dataverse relationship shapes |
| `ds_portaluserpreassignments` | `portal_preassignments` | Consumed on first Entra login (`app/services/provisioning.py`) |

External IDs / traceability: `external_id_map` was deferred at launch (FLOW.md §6 revision note) since no concrete requirement for record-level Dataverse-to-SQL traceability has been confirmed. If cutover reconciliation needs to trace a specific new-SQL row back to its Dataverse origin, add this table before that reconciliation pass, keyed by (`source_system`, `source_table`, `source_id`, `target_table`, `target_id`).

## Validation evidence to date

No live BambooHR or Dataverse data has been used. Validation is fixture-based (`apps/api/tests/integration/test_sync.py`):

1. **Idempotency**: running the same fixture sync twice produces identical row counts for clients, employees, employee-client assignments, leave types, leave balances, and leave requests — zero duplicates (`test_case_14_repeated_live_sync_is_idempotent`).
2. **Fetch-failure resilience**: a simulated Client Details fetch failure for one employee, in the same run where another employee genuinely has zero current clients, closes only the genuine removal and leaves the failed-fetch employee's assignment untouched (`test_case_15_fetch_failure_does_not_close_existing_assignment`).
3. **Dry-run isolation**: a `DRY_RUN` sync flushes every stage (so counts are real) then rolls back the entire transaction — nothing persists (`test_dry_run_persists_nothing`).
4. **Safe client resolution**: the ported "explicit field → department-exact-match → bench default → disabled fallback" priority is unit-tested against the exact scenario that caused the legacy "blank client silently defaults to Dijital Team" bug (`tests/test_bamboo_upsert_rules.py::test_blank_client_never_silently_defaults_without_opt_in`).

## Live BambooHR sync results (real tenant, read-only)

Run via `apps/api/scripts/live_bamboo_sync.py --live`, twice, against
`apps/api/data/dev-live.db` (gitignored, separate from the synthetic
role-testing database):

| Metric | Run 1 | Run 2 (idempotency check) |
|---|---|---|
| Employees | 489 created | 0 created, 489 updated |
| Clients | 125 created | 0 created, 125 updated |
| Employee-client assignments | 330 created | 0 created, 330 updated |
| Leave types | 9 created | 0 created, 9 updated |
| Leave balance snapshots | 662 created | 0 created, 662 updated |
| Leave requests | 1,889 created | 0 created, 1,889 updated |

Direct SQL duplicate-key queries after run 2 confirm zero duplicate
employees, clients, assignment source keys, or leave-request Bamboo IDs.
331 of 489 employees are active; 158 inactive; 10 landed on the Internal
Bench default; 3 employees had an informational "ambiguous" duplicate
Client Details row (same client, two rows — matches the legacy system's
own documented split-schedule case, not a wrong-client placement); 192
leave requests were skipped (predominantly historical requests tied to
now-inactive employees, which the sync correctly excludes from the
active-employee scope).

A real cold-start correctness bug was found and fixed during the dry run
before any write: department-fallback client matching only checked
already-persisted clients in the database, so on a first/empty run it
could not match a client that was only just discovered via another
employee's Client Details row within the same run. Fixed with a two-pass
resolution in `app/integrations/bamboo/source.py` (pass 1 discovers every
client via explicit Client Details rows; pass 2 runs department fallback
against the full discovered-plus-persisted client set). Re-running the
dry run resolved both previously-unmatched department values with no
employee ever placed under an incorrect client.

## UAT Round 3 - Dijital Team / Internal Bench classification split

`e4f5a6b7c8d9` (see `docs/operations/DEPLOYMENT_RUNBOOK.md`'s migration history) fixes
the conflation bug reported by the business owner: before this migration,
`Client.is_internal_bench` was a boolean set purely by name-matching
"Dijital Team", so a genuine internal Dijital Team employee and a genuine
bench/unassigned employee resolved to the exact same client row and were
indistinguishable. `Client.classification` (`external` | `dijital_team` |
`internal_bench` | `needs_review`) is now the source of truth;
`is_internal_bench` is kept strictly in sync with it.

The migration itself only ever does one thing to existing data: every
`Client` row that was `is_internal_bench=True` before the migration (in
practice, this repo's `dev-live.db` has exactly one such row) is moved to
`classification="needs_review"` (`is_internal_bench` flips to `False` as
a consequence) and its `source_key` is retired (suffixed
`:legacy-needs-review`) so a future sync can never silently rematch and
re-contaminate it. It does **not** attempt to guess which employees on
that row are genuinely Dijital Team vs. genuinely bench — see below.

**Why no automatic reclassification happened**: `Employee` and
`EmployeeClientAssignment` do not persist the raw BambooHR Department or
explicit-Client-field value that originally produced an assignment to
the ambiguous row — only the already-resolved `client_id` is stored.
There is therefore no authoritative evidence in this database alone to
re-derive who's genuinely Dijital Team vs. genuinely bench. Real
reconciliation requires `apps/api/scripts/reconcile_dijital_team_classification.py`
run with an authoritative `--source-file` export (or a future authorized
live BambooHR sync, which was explicitly out of scope this round).

To check whether any employees are still on the `needs_review` row, and
reconcile them once an authoritative source export is available:

```powershell
cd apps\api
# Report-only (no source file) - lists who is affected, states plainly
# that no authoritative evidence is available in this database:
.venv\Scripts\python.exe scripts\reconcile_dijital_team_classification.py `
    --database-url sqlite:///./data/dev-live.db

# Dry-run against a supplied evidence export (never fetched live):
.venv\Scripts\python.exe scripts\reconcile_dijital_team_classification.py `
    --database-url sqlite:///./data/dev-live.db --source-file export.json

# Apply, once the dry-run report above has been reviewed and approved:
.venv\Scripts\python.exe scripts\reconcile_dijital_team_classification.py `
    --database-url sqlite:///./data/dev-live.db --source-file export.json --apply
```

This has **not** been run with `--apply` against `dev-live.db` this
round — no `--source-file` evidence export was supplied, and running it
live-authorized against BambooHR was explicitly out of scope. Until it
is, any employee on the legacy row displays as "Needs Review" everywhere
(Assigned Team, Leave, Admin, exports, Analytics, View-As) — never as
Dijital Team, never as Internal Bench, and never counted in either
bucket's totals/filters.

## Known gap before a Dataverse cutover reconciliation

This pass validates the BambooHR-source half of the mapping table above
against the real source system. It does not read or compare against the
legacy Dataverse tables — a true cutover reconciliation (FLOW.md §16 step
3) still needs a read-only pass against the legacy Dataverse environment
to diff record-for-record, which has not been requested or authorized.
