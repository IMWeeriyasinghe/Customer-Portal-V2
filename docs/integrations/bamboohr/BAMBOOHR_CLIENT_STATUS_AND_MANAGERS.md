# BambooHR Client Status, Reporting Manager, and Multiple Client Managers

Implementation record for the correction pass that: (1) derives a
genuine `Client.is_active`, since BambooHR provides no direct client-
status field; (2) keeps the employee reporting manager (Diji BP) and the
per-client-engagement Client Manager as two structurally separate
concepts, the second of which can genuinely be more than one person per
client; (3) wires Client Manager SSO access derivation into
`compute_scope()`, reconciled against the earlier "no auto-grant"
decision in `docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md` §6.

## 1. Client active/inactive derivation

**Confirmed (not assumed): BambooHR has no client-status field.** The
legacy codebase's `sync_clients.py` writes `ds_status` as
write-only-active on every upsert — it is never set to inactive. The
only "inactive" mechanism legacy has is a separate, disabled-by-default
(`CLIENT_DELETE_MISSING_FROM_DATAVERSE`) physical delete, which this
project deliberately does not replicate (clients must never disappear;
history/reporting must survive).

**Rule implemented** (`sync_client_active_status_stage`,
`apps/api/app/services/sync/stages.py`): a client is active when at
least one ACTIVE BambooHR employee has a CURRENT Client Details
assignment to it. Runs once per sync, after
`sync_employee_client_assignments_stage` has closed/created this run's
assignments, so it always reads the post-sync truth.

**Safety gate**: if any employee's Client Details fetch failed this run
(`fetch_failed_employee_bamboo_ids` non-empty), deactivation is
suppressed entirely for the whole run — a partial/incomplete fetch must
never be read as "this client lost its last employee." Activation/
reactivation is never suppressed (it only ever adds evidence). A client
is never physically deleted; only `is_active` flips.

**Counts returned** (`SyncRun.step_results["client_active_status"]`):
`active`, `newly_discovered`, `reactivated`, `newly_inactive`,
`unchanged`, `unresolved` (non-qualifying clients left untouched because
the run was incomplete).

**Tests**: `apps/api/tests/integration/test_client_active_status_sync.py`
(10 tests) — one/multiple qualifying assignments, becomes inactive when
the last assignment closes, reactivation, an inactive employee's
assignment alone never keeps a client active, partial-fetch-failure
suppression (including the case where the client's *own* qualifying
employee didn't fail but a *different* employee in the same run did),
repeated-sync idempotency, never physically deleted.

## 2. Employee reporting manager vs per-client Client Manager

Two BambooHR-sourced identities that must never be conflated (see
`docs/integrations/bamboohr/BAMBOO_MAPPING.md` and `docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md`):

- **Employee reporting manager / Diji BP** — from `supervisorEId` (Job
  Information), one per employee, stored directly on `Employee`
  (`manager_bamboo_id`, `manager_name`, `manager_email`).
- **Client Manager** — from the Client Details table, one per
  client-engagement row, genuinely multiple per client. Normalized into
  `ClientManager` + `EmployeeClientAssignmentManager`
  (`apps/api/app/models/client_manager.py`), never a scalar column.

**Bulk in-memory resolution** (`apps/api/app/integrations/bamboo/source.py`):
reporting-manager identity is resolved from an in-memory
`employee_identity_index` built from this run's already-fetched employee
population first; a live `get_employee_fields` call only happens for a
supervisor id not found in that index (e.g. inactive/terminated, or
lacking a work email in the bulk report). `_safe_fetch_supervisor_identity`
preserves the manager id and name even when the email is invisible to
the API key — it only returns nothing when both are unresolvable.

**Client Manager identity rule** (`apps/api/app/repositories/client_managers.py`):
a manager row is keyed by normalized email when the source provides one
— the only reliable de-duplication key. A manager row without an email
is never merged with anything by name similarity; it is scoped to its
own Client Details row instead. A stale link (manager no longer present
in a Client Details row) is closed (`is_current = False`), never
deleted.

**Tests**: `apps/api/tests/test_bamboo_reports_to_and_client_manager.py`
(8 tests — including a dedicated proof that the bulk-index path avoids
the extra API call), `apps/api/tests/integration/test_client_managers_sync.py`
(7 tests — multiple managers per client, no-merge-by-name, one manager
across two employees, one employee with a different manager per client,
close-not-delete).

## 3. Client Manager SSO access derivation (compute_scope)

**Reconciliation with the earlier "no auto-grant" decision**
(`docs/integrations/bamboohr/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md` §6): that decision was
about *creating* a relationship — BambooHR data alone must never be
sufficient to grant a user Client Manager status for a client. This
still holds. What changed is *once a CLIENT_MANAGER `UserClientAssignment`
already exists and is admin-approved for a specific client*,
`compute_scope()` (`apps/api/app/services/scope.py`) additionally
resolves that manager's visible employees at that client by matching
their own verified login email (`User.email_normalized`) against
`ClientManager.manager_email_normalized`, scoped to that exact
`client_id`, following only `is_current=True` junction rows to `CURRENT`
assignments. This unions with (does not replace) the existing
portal-curated `ManagerEmployeeAssignment` team-scoped mechanism.

Guarantees enforced and tested:
- No relationship, no visibility — an email match with no approved
  `UserClientAssignment` grants nothing.
- Never crosses into a different client, even if the same email is a
  Client Manager there too — only clients with an active, approved
  relationship for that caller are eligible.
- Never grants Diji BP visibility (a wholly separate table/resolution,
  `_bp_employee_ids`) and never the reverse.
- A stale (`is_current=False`) junction link grants nothing.

**Tests**: `apps/api/tests/authorization/test_client_manager_bamboo_derived_scope.py`
(6 tests).

## 4. Migration and real-data verification

Migration `c9d0e1f2a3b4` (`client_managers`,
`employee_client_assignment_managers`) applied to both `apps/api/dev.db`
and `apps/api/data/dev-live.db` on 2026-08-20, after timestamped backups
(`*.bak_20260820_063348`) and row-count verification (unchanged: 489
employees / 126 clients / 331 assignments in `dev-live.db` before and
after). Single Alembic head confirmed on both databases post-migration.

A live BambooHR sync (`apps/api/scripts/live_bamboo_sync.py --live`,
explicitly authorized) was then run against `dev-live.db` to populate
real verification data with the corrected mapping (the database's
previous sync predated this correction pass and had every manager field
blank). Results, `SUCCESS`, verified by direct read-only query:

- 491 employees total, 333 active. 317 employees now have a resolved
  `manager_bamboo_id`/`manager_name`/`manager_email` (16 active
  employees have no resolvable manager at all — genuinely top-of-chain
  or unresolvable, not a mapping defect).
- Required lookup — bamboo id `366`, first name Madushanka, last name
  Weeriyasinghe, status Active: `manager_bamboo_id="115"`,
  `manager_name="Peter Ward"`, `manager_email="peter@dijitalteam.com"`.
- Clients: 128 active, 1 inactive. The one inactive client is the
  legacy "Dijital Team" pseudo-client row itself (`source_key
  "dijitalteam"`, `classification="dijital_team"`) — it has zero
  current Client Details assignments this run, consistent with genuine
  internal Dijital Team staff not carrying a client-engagement row; not
  a defect, but flagged here as an observation worth the business
  owner's confirmation.
- `client_managers`: 193 rows, 312 current junction links. Several
  clients have more than one manager, e.g. blueAPACHE (10 distinct
  managers), Dijital Team (8), Tecala (4), eManaged (4), Intuity
  Technologies (3) — the multiple-managers-per-client case is real, not
  hypothetical.
- Zero orphaned junction rows, zero duplicate normalized-email manager
  rows for the same client (no merge-by-name-alone bug), zero
  unresolved manager-email cases where an id/name pair was present but
  discarded.
- Full backend suite: 305 passed after the schema/sync/scope changes;
  `ruff` clean on every changed/added file.

## 5. Known limitations / open items

- The reactivation/newly-inactive counters are computed once per full
  sync run; there is no separate "client status changed" notification
  surfaced to admins yet (not requested by the brief — flagged for
  awareness only).
- No API/schema exposure of `client_managers` data to the frontend yet
  — only server-side `compute_scope()` consumes it so far. Add a
  Pydantic schema/endpoint field if the Admin UI needs to display Client
  Manager identities directly.
- The "Dijital Team" client going inactive this run (§4) is worth a
  business-owner confirmation that genuine Dijital Team employees are
  not expected to carry a Client Details row at all.
