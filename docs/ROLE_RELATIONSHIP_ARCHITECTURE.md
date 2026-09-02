# Role, Relationship, Source, and Effective-Scope Architecture

This document is the evidence-based investigation summary and final
architecture record for the role/relationship/source/scope separation
pass. Every claim below is backed by the repository as it existed before
this pass, cited by file:line; changes made in this pass are called out
explicitly as such.

## 1. The five concepts, and how the repo represents each today

| Concept | Representation before this pass | Representation after this pass |
|---|---|---|
| Portal role | `User.is_portal_admin` (boolean) + `UserClientAssignment.assignment_type` (CLIENT_USER/CLIENT_MANAGER/DIJI_CS) + *implied* by `EmployeeBPAssignment` row existence (DIJI_BP has no constant) | Unchanged — deliberately not unified into a single `role` table this pass (see §9, open question) |
| Business relationship | `UserClientAssignment`, `ManagerEmployeeAssignment`, `EmployeeBPAssignment` | Unchanged shape, now carries `source`/`effective_start`/`effective_end`/consistent actor fields |
| Effective access scope | `app/services/scope.py::compute_scope()` | Unchanged logic (already correctly separate from role/relationship) |
| Relationship source | **Did not exist as a column anywhere** — real, but only by convention/docs | New `source` column (`BAMBOO_HR`\|`PORTAL`\|`SYSTEM`\|`LEGACY_MIGRATION`) on all three relationship tables |
| Employee/client classification | `Client.classification` (UAT Round 3) | Unchanged — already correctly separate from portal role |

## 2. Final role matrix

| Role | Code constant | DB representation | Source today | Scope (compute_scope) | Gap closed this pass |
|---|---|---|---|---|---|
| Portal Admin | `PORTAL_ADMIN_ROLE` (`provisioning.py:39`, string literal, not an assignment_type) | `User.is_portal_admin` | Portal only (preassignment or `promote_portal_admin.py` CLI) | `scope.py:60-64` — unbounded, `can_see_*` always `True` | None found beyond documentation |
| Diji CS | `DIJI_CS` (`assignment.py:13`) | `UserClientAssignment.assignment_type` | Portal only — no BambooHR CS field exists | `scope.py:96-98` — union of assigned clients' current employees | None |
| Diji BP | **No constant** — string literal `"DIJI_BP"` only in comments/UI | `EmployeeBPAssignment` row existence | Portal only — `supervisorEId` exists in BambooHR but is never fetched (`BAMBOO_MAPPING.md:155-160`) | `scope.py:112,147-153` — employee-level only, **never** expands to the employee's client | Preassignment black hole fixed (§5); `client_id_hint` UUID-comparison crash fixed (§5) |
| Client Manager (client-wide) | `CLIENT_MANAGER` + `manager_scope=CLIENT_WIDE` | `UserClientAssignment` | Portal only — `manager_email`/`manager_name` synced from BambooHR are informational-only (`employee.py:30-31`), never read to grant access | `scope.py:100-103` | None |
| Client Manager (team-scoped) | `CLIENT_MANAGER` + `manager_scope=TEAM_SCOPED` | `UserClientAssignment` + `ManagerEmployeeAssignment` | Portal only | `scope.py:104-110` — explicit team members only, no whole-client fallback | `ManagerEmployeeAssignment` now has actor fields (previously had none) |
| Client User | `CLIENT_USER` | `UserClientAssignment` | Portal only, including via preassignment | `scope.py:96-98` | Preassignment activation crash fixed (§5) |
| No active relationship | Not a role — absence of any `ACTIVE` relationship | N/A | N/A | Empty scope, fail-closed | Unchanged, correct today |
| Revoked relationship | `status=REVOKED` on the relevant table | N/A | N/A | Contributes nothing to scope | Unchanged, correct today |
| Needs Review (classification, not a role) | `Client.classification="needs_review"` | `clients` table | N/A | Excluded from Dijital Team/Internal Bench counts (UAT Round 3) | Not a role — correctly kept separate |

**Multi-role today**: `compute_scope()` already iterates every active assignment and unions the result (`scope.py:66-114`) — a user can legitimately hold DIJI_CS + CLIENT_MANAGER + DIJI_BP simultaneously and see the union. No test previously covered this combination; see §7.

## 3. Final source-of-truth matrix

Confirmed by re-reading every sync stage (`app/services/sync/stages.py`) and `docs/BAMBOO_MAPPING.md:144-148`'s own authorization-boundary statement:

| Table | Written by BambooHR sync? | Written by Admin/portal? | New `source` column value observed |
|---|---|---|---|
| `clients` | Yes | Indirectly (name discovery) | N/A (uses `classification`, not `source`) |
| `employees` | Yes | No | N/A |
| `employee_client_assignments` | Yes, exclusively | No | N/A (Bamboo-only table, no ambiguity to record) |
| `user_client_assignments` | **No, never** | Yes, exclusively | `PORTAL` (100% of existing rows, confirmed via direct query on `dev.db`/`dev-live.db` after migration) |
| `manager_employee_assignments` | **No, never** | Yes, exclusively | `PORTAL` |
| `employee_bp_assignments` | **No, never** | Yes, exclusively | `PORTAL` |
| `portal_preassignments` | No | Yes | N/A (pre-relationship intent, not a relationship) |

**No BambooHR field currently produces a Diji BP or Client Manager relationship.** This is not an oversight to silently correct — `docs/FLOW.md:178` already states the intended policy ("supervisorEId may propose a BP candidate but must not silently grant access"), and BAMBOO_MAPPING.md already defers actually building that pipeline. **(Superseded 2026-09-02 — `docs/DERIVED_ACCESS_ROLLOUT.md` §1: BambooHR "Reports To" == Portal Business Partner is now an approved rule; BP and team-scoped CM are derived directly from BambooHR into `derived_access_grants`, behind default-off kill switches.)** This pass keeps both roles portal-managed, as the brief instructs when BambooHR mapping is unconfirmed, and adds the `source` column so a future, separately-authorized import path has somewhere real to record `BAMBOO_HR` provenance without conflating it with portal-granted rows.

## 4. Effective-scope matrix (unchanged logic, now documented explicitly)

```
Portal Admin:      all authorized clients + all authorized employees + Admin functions
Diji CS:           explicitly assigned clients -> current employees for those clients -> leave data
Diji BP:           explicitly assigned employees -> those employees' current client (display only, never expands to the client) -> leave data
Client Manager
  (client-wide):   explicitly assigned clients -> current employees for those clients -> leave data
  (team-scoped):   explicitly assigned employees within explicitly assigned clients -> leave data (no whole-client fallback)
Client User:       explicitly assigned clients -> current employees for those clients -> leave data
No active access:  no client or employee business data
```

Verified against `app/services/scope.py` line-by-line during investigation; matches `docs/FLOW.md:164-171`'s own documented matrix exactly. **No code change was needed here** — this is a confirmation, not a fix.

## 5. Real bugs found and fixed this pass

Confirmed by evidence, not by assumption — each was reproduced by a failing test before being fixed:

1. **`_activate_preassignment` crashed whenever a `client_id_hint` actually resolved to a real client** (`provisioning.py:96`, before fix). It compared a plain Python `str` against the Uuid-typed `Client.id` column; SQLAlchemy's native Uuid bind processor requires an actual `uuid.UUID` object, so this raised `AttributeError: 'str' object has no attribute 'hex'` unconditionally. **This meant the one fully-automated relationship-granting path in the whole system (preassignment activation on first SSO login) had never worked whenever it actually had a client to grant** — no existing test exercised this end-to-end with a real client. Fixed by parsing the hint with `uuid.UUID(...)` before the query, with a defensive `except` for a malformed hint (the field is an unconstrained `String(64)`, not an FK — see §8).
2. **An admin-approved preassignment (`PENDING` → `APPROVED` via the only admin PATCH action available) could never activate** — `get_or_provision_user`'s matching query only ever matched `STATUS_PENDING` (`provisioning.py:165`, before fix), so "Approve" silently became a permanent access denial. Fixed by matching `status.in_((STATUS_PENDING, STATUS_APPROVED))`.
3. **`DIJI_BP` was offered as a selectable preassignment `intended_role`** (both `_VALID_PREASSIGNMENT_ROLES` in `admin.py` and `PREASSIGNMENT_ROLES` in `AdminView.tsx`) **but could never activate** — `PortalPreassignment` has only `client_id_hint`, no `employee_id_hint`, and `_activate_preassignment`'s own explicit no-op (`provisioning.py:86-91`, unchanged) skips any role outside `_ACTIVATABLE_CLIENT_ROLES`. Fixed by removing `DIJI_BP` from both selectable-role lists with an explanatory comment; a Diji BP relationship for an already-provisioned user is still created directly via `POST /admin/employee-bp-assignments`, which already works correctly.
4. **Duplicate normalized email across two Entra object ids was undetected.** `email_normalized` is indexed but not unique (`user.py:21`), and `get_or_provision_user` did no duplicate check. A hard unique DB constraint was deliberately **not** added — `entra_object_id`, not email, is this module's own stated trusted identity (`provisioning.py:8-10`), and a legitimate oid-rotation scenario (the same real person re-authenticating with a new object id after a tenant-side identity change) must not be turned into a failed login. Instead, `get_or_provision_user` now records an `identity.duplicate_email_detected` audit event (actor = the new user, target = the pre-existing one) whenever a new user is provisioned with an email matching an existing user — visible for admin review, never blocking sign-in.

## 6. Schema changes made this pass

Migration `a7b8c9d0e1f2` (additive only, `server_default='PORTAL'` backfills every existing row with zero data loss — verified: `dev.db` 7 `user_client_assignments` rows before/after, `dev-live.db` 0 rows before/after, both 100% `PORTAL` after):

- `user_client_assignments`: `+source`, `+effective_start`, `+effective_end`
- `manager_employee_assignments`: `+source`, `+effective_start`, `+effective_end`, `+granted_by_user_id`, `+revoked_by_user_id` (this table previously had **no actor fields at all**, unlike the other two)
- `employee_bp_assignments`: `+source`, `+effective_start`, `+effective_end`, `+granted_by_user_id`, `+revoked_by_user_id` (same gap)

New constants in `app/models/assignment.py`: `SOURCE_BAMBOO_HR`, `SOURCE_PORTAL`, `SOURCE_SYSTEM`, `SOURCE_LEGACY_MIGRATION`, `RELATIONSHIP_SOURCES`.

### Migration / rollback (PowerShell, mirrors `docs/DEPLOYMENT_RUNBOOK.md`'s existing pattern)

```powershell
cd apps\api
Copy-Item -Path .\data\dev-live.db -Destination .\data\dev-live-before-role-relationship-migration.db
.venv\Scripts\python.exe -m alembic current
.venv\Scripts\python.exe -m alembic heads
$env:DATABASE_URL = "sqlite:///./data/dev-live.db"
.venv\Scripts\python.exe -m alembic upgrade head
Remove-Item Env:\DATABASE_URL
# verify: row counts equal before/after, every existing row has source='PORTAL'
.venv\Scripts\python.exe -c "
import sqlite3
b = sqlite3.connect('data/dev-live-before-role-relationship-migration.db')
a = sqlite3.connect('data/dev-live.db')
print('before:', b.execute('SELECT count(*) FROM user_client_assignments').fetchone())
print('after: ', a.execute('SELECT count(*) FROM user_client_assignments').fetchone())
print(a.execute(\"SELECT source, count(*) FROM user_client_assignments GROUP BY source\").fetchall())
"
# rollback if needed:
.venv\Scripts\python.exe -m alembic downgrade -1
# or, to restore the pre-migration file directly:
Copy-Item -Path .\data\dev-live-before-role-relationship-migration.db -Destination .\data\dev-live.db -Force
```

Applied and verified this pass against both `dev.db` and `data/dev-live.db` (local development databases). **Not applied to any UAT/Production database** — none exists yet per `docs/DELIVERY_STATUS.md`.

## 7. API changes

- `AdminUserRelationshipOut`, `AdminUserBPAssignmentOut`, `RelationshipOut`, `UserClientAssignmentOut`, `ManagerEmployeeAssignmentOut`, `EmployeeBPAssignmentOut` (`app/schemas/admin.py`) all gained `source: str = "PORTAL"`, threaded through from the model in every endpoint that returns them (`app/api/v1/admin.py`).
- `POST /admin/preassignments` now rejects `intended_role="DIJI_BP"` with `400` (previously silently accepted and never activated).
- No breaking changes — `source` is additive on every response shape, and existing consumers that don't read it are unaffected.

## 8. SSO / identity matching behavior (confirmed, unchanged this pass)

- `entra_object_id` is the sole trusted identity for an already-provisioned user (`provisioning.py:133`) — email is never used to re-match.
- Email resolution tries `preferred_username`, `email`, `upn`, `unique_name` in order, first non-blank wins (`provisioning.py:46,53-68`).
- Normalization: `.strip().lower()` (`provisioning.py:49-50`) — case-insensitive, whitespace-trimmed. No Unicode normalization or alias canonicalization (not required by any evidence found).
- A blank/unresolvable email is a structured 401 before `get_or_provision_user` is even reached (`deps.py`'s `missing_email_claim`).
- Duplicate normalized email across two identities: now detected and audited (§5 item 4), never blocks sign-in.
- `client_id_hint` on a preassignment is a plain `String(64)`, not an FK (`preassignment.py:21`, unchanged) — a malformed or stale value is handled defensively (§5 item 1) rather than assumed well-formed.

## 9. Conflict and Needs Review handling

- **Overlapping relationships**: `compute_scope()` already unions all active relationships (confirmed, not changed) — this pass did not add a "narrower wins" precedence model, because the repo's own stated design already treats union as intentional (`FLOW.md:164-171`'s matrix describes each role's contribution additively) and changing that semantic is a genuine business decision, not a bug (see open question §10.3).
- **`needs_review` client classification** (UAT Round 3) remains correctly separate from role/relationship — a `needs_review` client contributes to no role's scope, per the existing Round 3 tests.
- **Duplicate BambooHR + Portal relationship**: cannot currently occur for `user_client_assignments`/`manager_employee_assignments`/`employee_bp_assignments` since BambooHR never writes to any of them (§3) — this scenario has no real data to exercise yet. The `source` column exists so it becomes representable and testable the moment any import path is built.

## 10. Admin "People & Relationships" experience — scope of this pass

The brief's full 8-subsection redesign (Portal Users / Roles / Client Relationships / Employee Support Relationships / Imported Relationships / Portal-Managed Relationships / Needs Review / Relationship History as distinct areas, with a renamed top-level category) was **not** built this pass, given the volume of concurrent work already in flight. What **was** done:

- A `SourceBadge` component (`ui/Badge.tsx`) now visually distinguishes BambooHR-imported from Portal-managed records wherever a relationship is shown (Access & Relationships table, per-user relationship/BP-assignment detail lists).
- Every relationship-returning API response carries `source`, so the data needed for the fuller redesign already exists and is tested.
- The existing 6-category Admin IA (Overview / Access & Relationships / Team Assignments / Dashboard Content / Data Synchronization / Audit & Diagnostics) was preserved rather than restructured mid-flight.

**This is a genuine, acknowledged gap, not a claim of completion** — the full People & Relationships redesign (rename, 8 distinct subsections, imported-vs-portal visual separation at the category level, Needs Review as its own area) is real remaining work for a dedicated follow-up pass.

## 11. Test evidence

New/updated tests this pass: `tests/authorization/test_relationship_source.py` (3 tests — source surfaced on grant response, list, and user-detail views), `tests/test_portal_admin_bootstrap.py` (+2 — APPROVED activation, duplicate-email audit), `tests/authorization/test_admin_more.py` (+1 — DIJI_BP preassignment rejection; 1 existing test fixed to stop using the now-rejected DIJI_BP role). Full backend suite: **274/274 passing**. Frontend: **115/115 passing** (+1 for the Source badge). `tsc --noEmit`, ESLint, and `next build` all clean.

## 12. Genuine open questions for the business owner

Everything about *current* system behavior was resolvable from the repository. These four require an actual business decision — none of them blocked the work above, which proceeds with the repository's own already-documented defaults:

1. **May one employee have more than one simultaneously active Diji BP?** `assignment.py`'s docstring calls "one active BP per employee" the launch default, and `FLOW.md:604` already flags this as an open final decision — nothing in the code enforces single-BP-per-employee today, and this pass deliberately did not add that enforcement (it would be inventing a business rule the repo itself documents as undecided).
2. **Should BambooHR's `supervisorEId` be imported as a Diji BP *proposal*** (never auto-granted, per `FLOW.md:178`)? No such pipeline exists today; building one is new functionality, not a bug fix, and needs explicit prioritization/authorization — including confirming `supervisorEId` is actually populated with usable data in this tenant (smallest concrete evidence needed: a sample export showing the field for a handful of real employees).
   **RESOLVED 2026-09-02 (owner):** `supervisorEId` is imported and *auto-derives* employee-level BP access (not merely a proposal), behind default-off kill switches, audited and revocable. Data confirmed usable — 322 employees carry a non-blank `manager_email` in both UAT and Production as of 2026-09-02. See `docs/DERIVED_ACCESS_ROLLOUT.md`.
3. **When a user holds overlapping relationships (e.g. both DIJI_CS and CLIENT_MANAGER/TEAM_SCOPED on the same client), is the current union-of-all-active-relationships behavior the intended final semantic**, or should a narrower relationship type restrict rather than simply add to a broader one? The repo implements union without ever recording this as a deliberate choice versus an accident of "no precedence code was ever written."
4. **Should a Diji BP relationship be automatically revoked when the employee's current BambooHR client assignment changes?** Today, sync only removes BP rows when an employee is physically purged as confirmed-inactive (`employee_cleanup.py:120`) — a client change alone leaves the BP relationship untouched, with no recorded decision either way.
