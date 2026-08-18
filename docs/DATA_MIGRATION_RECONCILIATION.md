# Data Migration & Reconciliation

Status: **no real data has been migrated or reconciled yet** — this document records the mapping design and the validation evidence that exists so far (fixture-based sync tests), not a completed cutover reconciliation against live BambooHR/legacy Dataverse data.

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

## Known gap before a real reconciliation pass

The BambooHR-fetch-to-normalized-row glue (calling `BambooHRClient` and mapping its raw responses into the row shapes `app/services/sync/stages.py` consumes) is not wired end-to-end yet — see `docs/DELIVERY_STATUS.md`. Until it exists, there is no way to run the sync against real BambooHR data, and therefore no real reconciliation counts (created/updated/skipped/failed/duplicate) to report against the legacy system yet. This is the next concrete step before any cutover reconciliation can begin (FLOW.md §16 step 3).
