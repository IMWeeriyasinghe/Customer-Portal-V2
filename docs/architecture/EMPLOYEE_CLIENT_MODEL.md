# Employee-Client Assignment Model: Inventory, Legacy Mapping, and Internal Bench

This document is the required pre-schema-change inventory and legacy-concept
mapping for the multi-client / Internal Bench authorization work. It is
written before (and now records) the one schema change that work actually
required — see "Schema decision" below for why nothing larger was needed.

## 1. Current table inventory (relevant subset)

| Table | Purpose | Key relationships |
|---|---|---|
| `employees` | One row per canonical BambooHR employee (`bamboo_employee_id` unique) | — |
| `clients` | One row per canonical client (real external client OR the Internal Bench pseudo-client) | — |
| `employee_client_assignments` | Many-to-many: which employee is assigned to which client, with lifecycle | `employee_id` → employees, `client_id` → clients; `status` (CURRENT/CLOSED), `source_key` (idempotent), `start_date`/`end_date` |
| `users` | One row per portal identity (Entra-authenticated) | — |
| `user_client_assignments` | A portal user's role at a client (CLIENT_USER/CLIENT_MANAGER/DIJI_CS) | `user_id` → users, `client_id` → clients |
| `manager_employee_assignments` | Explicit team membership for a TEAM_SCOPED manager | `user_client_assignment_id`, `employee_id` |
| `employee_bp_assignments` | Diji BP → employee (not client-scoped) | `user_id`, `employee_id` |
| `leave_balance_snapshots`, `leave_requests` | Attached to the canonical employee (`employee_id`), with an informational `client_id` | — |

**Key existing design property, confirmed correct before this work**: an
employee's client relationships already live entirely in
`employee_client_assignments`, a genuine many-to-many table — an employee
was never limited to one client at the schema level, and the canonical
`employees` row was never duplicated per client. The bugs found and fixed
by this work were in the **read path** (which relationship a query
returned), not in the underlying schema's cardinality.

## 2. Legacy Power Pages / Dataverse concept mapping

| Legacy concept | New model | Notes |
|---|---|---|
| `ds_bambooemployeedirectory` (one row per employee) | `employees` | Unchanged mapping, confirmed in `docs/operations/DATA_MIGRATION_RECONCILIATION.md` |
| `ds_clientdirectory` | `clients` | Unchanged |
| BambooHR "Client Details" per-employee table (multi-row, one row per client) | `employee_client_assignments` | Already multi-row per employee — this is exactly what makes multi-client support possible without a schema change |
| Legacy `dt.assignedstaff.js` admin-only "client select in the drawer" (Gate 0 finding, `docs/qa/UI_PARITY.md`) | `StaffDetail.client_relationships[]` (new API field) + `StaffTable.tsx`'s detail drawer | The legacy UI already exposed more than one client per employee to admins — this work restores that capability, which the initial Gate 4 build had narrowed to a single `client_id`/`client_name` field |
| Legacy Department = "Internal Bench" (client-side JS classification only, no explicit backend flag) | `clients.is_internal_bench` (new column) | The legacy system had no first-class Bench concept in Dataverse either — Bench was a Department string convention. This work makes it an explicit, authorization-enforced flag rather than an incidental naming convention |

## 3. Schema decision: one boolean column, not a new table

Before this change, Internal Bench existed only as a `Client` row named
"Dijital Team" (`BENCH_DEFAULT_CLIENT_NAME`) — indistinguishable in the
schema from a real external client. The only reason it wasn't visible to
external client users was that nobody had been granted a relationship to
it, which is an accident of admin behavior, not an enforced rule.

Options considered:
1. **A separate `internal_bench_assignments` table**, mirroring
   `employee_client_assignments` but for Bench. Rejected: this duplicates
   lifecycle tracking (status/dates/idempotent source keys) for a concept
   that is otherwise identical to a normal client assignment — the only
   thing that differs is *authorization treatment*, not the relationship
   shape.
2. **A flag on `employee_client_assignments`** (`is_bench` per row).
   Rejected: Bench is a property of the *client* (there is exactly one
   Bench pseudo-client system-wide), not of each individual assignment
   row — putting it on the assignment would require every future Bench
   assignment to remember to set it correctly, whereas a client-level flag
   is set once and is automatically correct for every assignment to that
   client.
3. **`clients.is_internal_bench: bool`** (chosen). Minimum change that
   makes Bench a first-class, queryable concept: `app/services/scope.py`
   can now enforce "external roles never see a bench-flagged client"
   directly in the authorization query, and `app/repositories/clients.py`
   derives the flag automatically from the client name during BambooHR
   sync (see `BENCH_CLIENT_NAME_NORMALIZED` in
   `app/integrations/bamboo/upsert_rules.py`) — no new sync logic, no new
   idempotency surface, no weakening of existing referential integrity or
   auditing.

Migration `ba3939136e14` adds the column (SQLite/Azure SQL-safe
`server_default=false`) and backfills any already-synced client literally
named "Dijital Team" — verified against both the synthetic and the real
`dev-live.db` databases.

## 4. Authorization fix: scope-aware, per-relationship queries

The second real bug this work found: `current_client_for_employee`
(`app/repositories/employees.py`) picked an **arbitrary** current
assignment for an employee, with no `ORDER BY` and no scope filter. For an
employee assigned to two clients, a caller authorized for only one of them
could receive the *other* client's name/id in the response — a real
information leak, not merely a display bug.

Fixed by `visible_client_relationships_for_employee`: every current
relationship for the employee, filtered to the caller's own
`scope.visible_client_ids` (or unfiltered only for Portal Admin), deduped
by `(employee_id, client_id)` via `SELECT DISTINCT` (collapsing accidental
duplicate current rows for the same relationship — e.g. a Bamboo
split-shift schedule producing two Client Details rows for one client —
into one authoritative relationship without needing to pick a "winning"
row, since the exposed fields are identical across duplicates), ordered by
client name for a stable deterministic "primary" pick. `GET
/api/v1/staff/{id}` now also accepts an optional `?client_id=` to request
a specific relationship explicitly, and always 404s (never leaks) for a
relationship outside the caller's scope.

## 5. Role visibility rules enforced (app/services/scope.py)

| Role | Bench visibility | Multi-client behavior |
|---|---|---|
| Portal Admin | Sees Bench (unrestricted) | Sees every relationship for every employee |
| Diji CS | Sees Bench only via an explicit DIJI_CS relationship to the bench-flagged client | Union of all their client relationships, per employee |
| Diji BP | Employee-scoped only (`employee_bp_assignments`), unaffected by client/Bench logic | N/A |
| Client-wide Manager / Client User | **Never** sees Bench, even with a stray CLIENT_MANAGER/CLIENT_USER relationship to the bench-flagged client (defense in depth — enforced in `compute_scope`, not just by admin discipline) | Only ever sees relationships to clients they themselves are assigned to |
| Team-scoped Manager | Explicit team members only (unchanged) | N/A |

## 6. Test coverage

`apps/api/tests/authorization/test_multi_client_and_bench.py` — the 10
required regression scenarios, each as a named test:

1–2. `test_scenario_1_and_2_anna_appears_once_per_authorized_client_view_never_duplicated`
3. `test_scenario_3_duplicate_current_rows_for_anna_and_client_a_render_as_one_relationship`
4. `test_scenario_4_client_a_user_cannot_obtain_anna_client_b_relationship` (plus explicit `?client_id=` 404 proof)
5. `test_scenario_5_internal_bench_employee_visible_and_labeled_for_authorized_internal_user`
6. `test_scenario_6_internal_bench_employee_never_appears_to_external_client_user`
7. `test_scenario_7_historical_assignment_does_not_appear_in_current_view`
8. `test_scenario_8_resync_does_not_duplicate_employees_or_assignments`
9. `test_scenario_9_leave_data_attached_to_canonical_employee_across_client_relationships`
10. `test_scenario_10_totals_and_search_respect_dedupe_and_visibility`

Plus `test_admin_and_cs_with_both_clients_see_both_of_annas_relationships`
and `test_scope_never_grants_bench_visibility_even_with_a_stray_client_user_relationship`
(defense-in-depth proof independent of the API layer, directly against
`compute_scope`).

## 7. Legacy functionality not fully reproducible (documented, not invented)

- The legacy `dt.assignedstaff.js` admin drawer's exact multi-client UI
  (a `<select>` to switch between a multi-client employee's clients) was
  not available for direct inspection beyond the Gate 0 findings already
  recorded in `docs/qa/UI_PARITY.md` (no exported `.source.html` for that
  drawer state). This work's `client_relationships` list is a good-faith,
  minimal reconstruction (comma-joined client names) consistent with that
  finding, not a pixel-exact reproduction — flagged here rather than
  silently assumed identical.
