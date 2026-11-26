# Correction: Active-Employees-Only Platform Database

This requirement **supersedes** the earlier assumption (UAT remediation
pass, 2026-08-19 — see `docs/releases/DELIVERY_STATUS.md`) that an inactive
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

No change was needed to `purge_confirmed_inactive_employees_stage`'s own
gating logic. The pipeline order **was** corrected in a second pass on
this same requirement (below, "Never insert or update from a non-Active
row"):

1. `sync_employees_stage` upserts **only** confirmed-Active rows.
   Corrected: it previously upserted every fetched employee, including
   ones BambooHR reported Inactive/Terminated, relying on purge to
   remove them afterward — a real (if brief, same-transaction) window
   where a non-Active employee existed as a platform row. See "Never
   insert or update from a non-Active row" below.
2. `reconcile_missing_employees_stage` soft-deactivates any employee
   currently Active in the DB but absent from this run's confirmed-
   active id set — this now uniformly covers both a genuinely-vanished
   employee AND one BambooHR still lists but reports Inactive/Terminated
   (both simply never appear in that set any more - see below), guarded
   against partial pagination, an empty/garbage response, and a >50%
   roster-shrink safety threshold (`RECONCILE_GUARD_RATIO`).
3. `purge_confirmed_inactive_employees_stage` — same run, immediately
   after — physically deletes every currently-confirmed-inactive
   employee and its dependents (`leave_requests`,
   `leave_balance_snapshots`, `manager_employee_assignments`,
   `employee_bp_assignments`, `employee_client_assignments`, in that
   FK-safe order), recording one `AuditEvent` per employee carrying only
   the `bamboo_employee_id` — never name, email, or DOB. Gated on
   `reconciliation_status == "applied"` (i.e. this run's employee fetch
   was itself verified complete and sane) and a resolvable actor —
   deliberately still conservative: physical deletion never runs off an
   unverified or partial fetch.

An "Unknown"-status employee (blank/unrecognized BambooHR status text)
is still deliberately never purge-eligible (`is_unknown_status`,
`app/services/employee_status.py`) — guessing that an unparseable status
means "safe to delete" would be worse than leaving the row for the next
sync to resolve. This is the one narrow, pre-existing, still-deliberate
exception to the invariant above; it is reported via
`count_unknown_status_employees`, never silently dropped or silently
treated as purge-eligible.

## Correction pass 2: never insert or update from a non-Active row

The first pass (above) fixed *reachability* of physical deletion but
left a real gap the owner's follow-up correction called out directly:
`sync_employees_stage` still upserted every fetched employee regardless
of status, meaning a brand-new Inactive/Terminated BambooHR employee
(one the platform DB had never seen before) would briefly become a real
`employees` row before the same run's purge stage removed them again —
a create-then-purge round trip, not "never persisted at all." It also
meant an *existing* employee whose status flipped could have their other
fields (name, job title, etc.) overwritten by a non-Active source row
before removal.

**Fix**, `app/integrations/bamboo/source.py`'s `build_sync_input`:

- The full BambooHR population is still fetched and partitioned in
  memory into three buckets via `is_active_status` /
  `is_confirmed_inactive` / (neither) — Active, confirmed Inactive/
  Terminated, and Unknown/unrecognized — each counted separately in
  `ReconciliationReport` (`active_employees`, `inactive_employees`, new
  `unknown_status_employees`).
- `SyncInput.employee_rows` (the list `sync_employees_stage` consumes)
  is filtered to the Active bucket only, right before `SyncInput` is
  constructed — every other computation upstream (Reports To
  resolution, Client Details fetch, leave balances/requests) already
  only ever iterated the active population, so this is the one place
  that needed the filter.
- A row's `status` field is now always `normalize_employee_status(status)`
  directly (previously a blank status was hand-mapped to `"Inactive"`
  instead of the correct `"Unknown"` — a real, if minor, pre-existing
  inconsistency with the three-way partition, fixed as part of this
  pass).

**Defense in depth, `app/services/sync/stages.py`'s `sync_employees_stage`**:
now hard-skips any row whose `status` isn't the canonical Active value,
regardless of what the caller passed — never trusts `build_sync_input`'s
filtering alone for something this consequential. Returns a new
`skipped_not_active` count.

**Defense in depth, `app/services/sync/orchestrator.py`**: the
`active_employee_bamboo_ids` set used to drive both
`reconcile_missing_employees_stage`'s `seen_bamboo_ids` and
`sync_employee_client_assignments_stage`'s closure logic is now derived
by actual status (`row["status"] == ACTIVE_STATUS_CANONICAL`), not by
mere presence in `employee_rows`. This closed a genuine second gap found
while writing this pass's tests: a hand-built `SyncInput` (or a future
caller) that left a non-Active row present in `employee_rows` would
otherwise have been read as "still active this run" by the orchestrator
even though `sync_employees_stage` itself correctly skipped inserting/
updating it — the employee's stale Active DB status would never get
corrected and their Client Details assignment would incorrectly stay
counted toward `client_active_status`.

Net effect: an inactive-in-BambooHR employee **the platform has never
seen before** now never creates a row at all, in any transaction, ever.
An **existing** Active employee whose BambooHR status has changed is
still reachable only through soft-deactivate-then-purge (steps 2–3
above) — never through a direct upsert with their now-inactive data.

**New/updated tests**:
- `tests/integration/test_active_only_employee_insertion.py` (new, 4
  tests) — a never-before-seen inactive employee is never inserted, even
  temporarily; same for an Unknown-status employee; `sync_employees_stage`
  defensively skips a non-Active row even if a caller includes one; an
  existing Active employee's fields are never overwritten by a stray
  non-Active source row.
- `tests/test_bamboo_source.py::test_build_sync_input_inactive_employee_excluded_from_persistence_entirely`
  (renamed/updated) — `sync_input.employee_rows` is empty, not
  containing the inactive employee with their real status.
- `tests/integration/test_sync_purge.py` — the four tests that
  previously simulated "an explicitly Inactive/Terminated row" by
  constructing a `SyncInput` with that status directly (impossible
  under the new contract) now seed an Active roster in one run and omit
  the employee from the next, matching how a real confirmed-inactive
  employee can now only ever arise.
- `tests/integration/test_client_active_status_sync.py` — the "an
  inactive employee's assignment alone doesn't keep a client active"
  test now deliberately keeps a non-Active row present in `employee_rows`
  (rather than omitting it) specifically to exercise the orchestrator's
  new defense-in-depth status derivation, with a second genuinely-active
  employee added so `RECONCILE_GUARD_RATIO`'s empty-response guard
  doesn't itself suppress the run.

## Open question — not yet resolved: Unknown-status employees

A follow-up correction from the owner began: *"The document currently
permits unknown-status employees to remain as a 'narrow exception.'
This contradicts: `Every persisted employee row represents a confirmed
Active BambooHR employee.`"* — but the message was cut off before
specifying what should actually happen to an Unknown-status row (delete
it too? keep reporting it but never delete? something else?).

**Deliberately not changed yet**, pending that clarification: an
Unknown-status employee is still never purge-eligible
(`is_unknown_status`, `app/services/employee_status.py`). This pass
already ensures a *new* Unknown-status employee is never inserted in
the first place (see above), which is the safe, unambiguous part of the
correction. What remains open is only whether an Unknown-status row that
somehow already exists (e.g. a genuinely garbled transient BambooHR API
response for someone who is actually still Active) should now also be
physically removed. Treating "ambiguous" the same as "confirmed
inactive" would be a real, deliberate policy change — worth getting
exactly right rather than guessed, since it's an irreversible action
that could delete a real active employee on nothing more than a bad API
response.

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
