# Correction: Active-Employees-Only Platform Database

This requirement **supersedes** the earlier assumption (UAT remediation
pass, 2026-08-19 — see `docs/DELIVERY_STATUS.md`) that an inactive
employee's row should be retained in the portal database "for history."
BambooHR remains the authoritative source and the sole system of record
for employment history; the portal database now only ever holds the
active operational roster.

## Invariant

```text
Every persisted employee row represents an employee currently classified
as Active by BambooHR.
```

- Active in BambooHR → the employee exists in `employees`, with current
  BambooHR-owned fields synchronized.
- Inactive in BambooHR (resigned/terminated, however BambooHR itself
  reports it) → on the next complete and successful sync, the employee
  row and every dependent platform row are physically removed. BambooHR
  itself is never written to or modified.

## What was already correct, and what actually needed fixing

The physical-deletion mechanism itself (`app/services/employee_cleanup.py`,
"UAT remediation round 2") already existed and already matched this
requirement almost exactly — its own docstring already said "the portal
only needs the active operational roster." Investigation found the
mechanism was real and safe but **not actually reachable from the one
real-world entrypoint that matters**:

- The admin-triggered HTTP sync (`POST /api/v1/admin/sync-runs`,
  `apps/api/app/api/v1/admin.py`) was already correct — it sets
  `sync_input.actor_user_id = admin.id` before calling `run_full_sync`.
- The standalone maintenance script (`apps/api/scripts/live_bamboo_sync.py`,
  the one used for the real dev-live.db sync run in this session's
  earlier Phase 8 verification) never set an actor at all. Because
  `AuditEvent.actor_user_id` is a mandatory FK,
  `purge_confirmed_inactive_employees_stage` silently reported
  `"status": "skipped_no_actor"` every time — confirmed directly: the
  earlier live sync run left all 158 confirmed-inactive employees in
  `data/dev-live.db` untouched, which is exactly the gap this
  requirement calls out.

## Fix

**`scripts/live_bamboo_sync.py`** now resolves a real actor before any
`--live` run: an explicit `--actor-email`, or — if omitted — the sole
Portal Admin user in the target database. Zero or more than one Portal
Admin with no `--actor-email` given is refused outright (never guessed)
rather than silently completing a "successful" sync that can't purge.
`--dry-run`/`--check`/`--migrate-only` are unaffected (dry-run already
explicitly skips purge; no writes happen either way).

No change was needed to the underlying pipeline order or the
`purge_confirmed_inactive_employees_stage` gating logic — both already
implemented the correct policy:

1. `sync_employees_stage` upserts every fetched employee, including
   ones BambooHR itself now reports Inactive/Terminated (their status
   flips immediately).
2. `reconcile_missing_employees_stage` soft-deactivates any employee
   entirely absent from a fully-fetched, pagination-confirmed response
   (genuinely removed from BambooHR, not merely reported inactive),
   guarded against partial pagination, an empty/garbage response, and a
   >50% roster-shrink safety threshold (`RECONCILE_GUARD_RATIO`).
3. `purge_confirmed_inactive_employees_stage` — same run, immediately
   after — physically deletes every currently-confirmed-inactive
   employee (both origins: (1) and (2) above) and its dependents
   (`leave_requests`, `leave_balance_snapshots`,
   `manager_employee_assignments`, `employee_bp_assignments`,
   `employee_client_assignments`, in that FK-safe order), recording one
   `AuditEvent` per employee carrying only the `bamboo_employee_id` —
   never name, email, or DOB. Gated on `reconciliation_status ==
   "applied"` (i.e. this run's employee fetch was itself verified
   complete and sane) and a resolvable actor — deliberately still
   conservative: physical deletion never runs off an unverified or
   partial fetch.

An "Unknown"-status employee (blank/unrecognized BambooHR status text)
is still deliberately never purge-eligible (`is_unknown_status`,
`app/services/employee_status.py`) — guessing that an unparseable status
means "safe to delete" would be worse than leaving the row for the next
sync to resolve. This is the one narrow, pre-existing, still-deliberate
exception to the invariant above; it is reported via
`count_unknown_status_employees`, never silently dropped or silently
treated as purge-eligible.

## Test changes

`apps/api/tests/integration/test_sync_reconciliation.py` previously
asserted the *old* end state directly ("row must be retained, never
hard-deleted") for a full `run_full_sync` call that never supplied an
actor — which was really only proving the no-actor fallback path, not
the target state. Corrected:

- `test_employee_vanished_from_bamboo_is_soft_deactivated_then_purged_in_the_same_run`
  — with a real actor supplied, the vanished employee's row (and its
  `EmployeeClientAssignment`) is now asserted **gone** by the end of the
  same successful run.
- `test_leave_history_is_purged_along_with_a_deactivated_employee` — same,
  for leave balance/request history.
- `test_reconciliation_without_an_actor_marks_inactive_but_does_not_purge`
  (new) — keeps the no-actor fallback covered explicitly, documented as
  the degenerate case `live_bamboo_sync.py` now refuses to produce for a
  real `--live` run.

`apps/api/tests/test_employee_cleanup.py` (physical-purge primitives:
deletion order, audit content, never touching active employees or
unrelated users) was already correct and needed no changes.

## Verification against real data

`data/dev-live.db` was backed up (`data/dev-live.db.bak_20260820_120745`),
then an authorized `scripts/live_bamboo_sync.py --live` run was executed
with the fix in place. Result, `SUCCESS`, `purge: {"status": "applied",
"purged": 158, ...}`. Verified directly by read-only query afterward:

- `employees`: 333 rows total, all 333 with `status = "Active"` — zero
  non-active rows remain.
- Zero orphaned rows in every dependent table checked
  (`leave_requests`, `leave_balance_snapshots`,
  `manager_employee_assignments`, `employee_bp_assignments`,
  `employee_client_assignments`).
- 158 `employee.purge` audit events recorded — one per removed
  employee, each carrying only `bamboo_employee_id`.

The invariant at the top of this document now holds exactly against the
real tenant's data.
