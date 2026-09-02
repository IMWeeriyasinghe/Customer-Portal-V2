# Derived Business Partner & Client Manager access — approved model and rollout

**Status:** approved business rule recorded; infrastructure and schema verified in all
three environments; **runtime activation in UAT and Production is in progress and not yet
operationally verified** (see §5).

This document is the single source of truth for the derived-access model and its rollout.
Where an older document conflicts with §1 below, this document supersedes it; the older
statements are kept for historical context with a dated "resolved" note.

---

## 1. Approved business rule (owner decision, 2026-09-02)

```
BambooHR "Reports To" / Reporting Manager / Supervisor  ==  Portal Business Partner
```

- In Customer Portal V2 the **Reporting Manager, Supervisor and Business Partner are the
  same person.** The Business Partner supports the team member / employee.
- **Business Partner access is derived** from BambooHR `Reports To` / `supervisorEId`,
  resolved to the supervisor's verified work email and matched to the portal identity
  (`users.email_normalized`, case-insensitive). It is **employee-level only**.
- Business Partner is **not** redesigned as a separate person and does **not** require an
  additional manual "Business Partner" field.
- **Client Manager remains a separate relationship**, sourced from the BambooHR Client
  Details "Client Manager" information, and stays restricted to the correctly linked
  client / team scope. It is always `TEAM_SCOPED` when derived — never client-wide.

**This supersedes** the earlier rule in `FLOW.md` §5 ("BambooHR `supervisorEId` may
propose a BP candidate but must not silently grant access") and the "deliberately did not
build an automatic tier-2 live grant" position and open questions in
`docs/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md` §6/§9 and
`docs/ROLE_RELATIONSHIP_ARCHITECTURE.md`. The derived grant is materialised behind the
independent kill switches in §3 and is fully auditable and independently revocable
(admin suppression), which addresses the risk that earlier position was protecting against.

Approver: repository / product owner (Madushanka Weeriyasinghe). Date: 2026-09-02.

---

## 2. Access boundaries (unchanged by this decision; restated for clarity)

| Relationship | Source | Grants | Never grants |
|---|---|---|---|
| **Business Partner (derived)** | `employees.manager_email` (BambooHR Reports To), status Active or FUTURE_STARTER | Visibility of exactly those employees (`visible_employee_ids`), `derived_business_partner = true` | The employees' client, their co-workers, a second/hidden client relationship, client-wide anything |
| **Client Manager (derived)** | `client_managers` (BambooHR Client Details) → `employee_client_assignment_managers` (`is_current`) → `employee_client_assignments` (`CURRENT`), minus `internal_bench` / `needs_review` clients | The client + exactly the currently-linked employees, `TEAM_SCOPED` | Client-wide access; a whole-client fallback when the junction set is empty (zero junctions ⇒ zero employees) |
| **Direct grants** (Client User / Client Manager / Diji CS / Portal Admin) | `user_client_assignments` etc. | Unchanged — the pre-existing `compute_scope()` logic | — |

Fail-closed behaviour (unchanged): blank / ambiguous / duplicate-oid email derives nothing
and revokes existing derived grants; an identity conflict quarantines the user and
`compute_scope()` then ignores **all** their derived grants (direct grants untouched) until
a clean reconcile clears it; revoked / suppressed grants contribute no scope; inactive
employees never produce a grant; a future starter is visible to a BP but has no leave
before start and no CM visibility without a CURRENT assignment.

---

## 3. Feature flags

Three independent, default-`false` kill switches (`apps/api/app/core/config.py`), exposed
non-sensitively on `GET /api/v1/config`:

| Flag | Gates |
|---|---|
| `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | The `reconcile_derived_access_stage` inside a BambooHR sync (scheduled + manual). Off ⇒ stage reports `{"status":"disabled"}`. Also gates the admin non-dry-run per-user reconcile together with the login flag. |
| `DERIVED_ACCESS_READ_ENABLED` | `compute_scope()` → `_apply_derived_grants()`. Off ⇒ derived grants are never read into any user's scope (including under View-As). |
| `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` | `deps.py::_maybe_reconcile_derived_access` — the throttled per-login narrow reconcile. |

Recommended enablement order per environment: **sync-reconcile → (verify) → read → (verify)
→ login-reconcile → (verify)**.

---

## 4. Per-environment state

| Setting | Dev | UAT | Production |
|---|---|---|---|
| `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | `true` (live) | `false` (target `true`) | `false` (target `true`) |
| `DERIVED_ACCESS_READ_ENABLED` | `true` (live) | `false` (target `true`) | `false` (target `true`) |
| `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` | `true` (live) | `false` (target `true`) | `false` (target `true`) |
| App commit | `8688fe9` (`dev-2026-08-30`) | `8688fe9` (`uat-2026-08-30`) | `8688fe9` (`prod-2026-08-30`) |
| `/openapi.json` SHA-256 | `712f2079…8baef` | identical | identical |
| Alembic head (verified in DB 2026-09-02) | `e2f3a4b5c6d7`¹ | `e2f3a4b5c6d7` ✅ | `e2f3a4b5c6d7` ✅ |
| `derived_access_grants` / `derived_access_suppressions` tables | present | present ✅ | present ✅ |
| `users.derived_access_reconciled_at` / `needs_derived_reconcile` / `derived_access_quarantined_at` | present | present ✅ | present ✅ |
| `derived_access_grants` unique index on `source_key` | present | `ix_derived_access_grants_source_key` (unique) ✅ | same (unique) ✅ |
| Existing derived grants | per Dev data | 0 | 0 |
| Recoverable point | free-tier serverless¹ | PITR from 2026-08-26; serverless | PITR from 2026-08-26; serverless; full copy `sqldb-…-prod-premigrate-20260830` retained |

¹ Dev SQL is the Azure SQL free offer and was auto-paused at the monthly free-compute cap;
`/health/ready` was timing out at audit time. Dev is not part of this rollout window;
Dev's derived-access flags have been `true` and exercised since 2026-08-30.

**Source-of-truth for the flags:** declared per environment in
`infra/main.<env>.bicepparam` (`derivedAccessReadEnabled`,
`derivedAccessLoginReconcileEnabled`, `derivedAccessSyncReconcileEnabled`) and wired through
`infra/main.bicep` → `infra/resources.bicep` into the API App Service settings. The param
values track the **live** state; flip each to `true` as its staged activation is verified,
and redeploy (or set the App Service setting and update the param in the same change).

---

## 5. Staged activation runbook (per environment: UAT first, then Production)

Prerequisites (all met as of 2026-09-02): schema verified at head, derived-access objects
present, recoverable point confirmed, `ENABLE_BAMBOO_SYNC_WRITES=true`, scheduler enabled,
no sync currently running.

Each numbered step requires a Portal Admin bearer token (or safe admin View-As for the
verification steps). On UAT / Production `ENVIRONMENT != "dev"`, so there is no dev-auth
bypass — an operator with a real Portal Admin sign-in performs these.

1. **Dry run.** `GET /api/v1/admin/derived-access/dry-run` (always available, zero writes).
   Review aggregate counts only — BP proposed, CM proposed, proposed revocations, unmatched
   / ambiguous / blank identities, compound-email fragments, suppressions respected, errors.
   Resolve any compound Client-Manager email parsing that would exclude a legitimate manager
   before proceeding.
2. **Enable sync-reconcile:** set `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED=true`, restart the
   API, trigger **one** LIVE sync (`POST /api/v1/admin/sync-runs` with `{"dry_run": false}`).
   Confirm the `derived_access` step is `applied` with the expected counts and no errors.
   No scope changes are visible yet (read still off).
3. **Enable read:** set `DERIVED_ACCESS_READ_ENABLED=true`, restart. Verify materialised
   scopes with admin View-As: a known BP sees exactly their reports (no client, no
   co-workers); a known Client Manager sees exactly their team; a standard user, an
   administrator, an inactive employee, a future starter, an out-of-scope employee, a
   cross-client user, a suppressed grant, and an ambiguous/unmatched identity all behave
   per §2. Check `/me`, Assigned Team, Leave, employee photo/details — out-of-scope ⇒ `404`.
4. **Enable login-reconcile:** set `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED=true`, restart.
   Verify a fresh sign-in runs one narrow reconcile and the user's scope is correct.
5. **Record** the result (env, flags, date/time + tz, approver, dry-run counts, LIVE
   reconcile counts, verification evidence) in `docs/ENVIRONMENT_RELEASES.md`, flip the
   matching `derivedAccess*` params in `infra/main.<env>.bicepparam` to `true`, and (for a
   release) tag.

**Do not proceed from UAT to Production** if UAT shows over-broad access, cross-client
disclosure, migration/schema errors, sync errors or auth failures.

## 6. Immediate rollback

Disable in this order, restart the API, confirm derived grants are no longer read and that
ordinary (direct-grant) access still works:

```
DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED=false
DERIVED_ACCESS_READ_ENABLED=false
DERIVED_ACCESS_SYNC_RECONCILE_ENABLED=false
```

Do **not** delete `derived_access_grants` rows during an emergency rollback — preserve them
for investigation; deletion is a separately-reviewed action. Trigger conditions: cross-
client / cross-team visibility, an incorrect BP/CM match, persistent authenticated `500`s,
schema mismatch, unexplained mass revocation, an ambiguous identity receiving access,
significant performance degradation, or inability to explain the source of a new grant.

---

## 7. Documentation superseded / to reconcile

| File | What changes |
|---|---|
| `FLOW.md` §5 | The `supervisorEId` "must not silently grant" bullet is superseded by §1 here (dated pointer added, history kept). |
| `docs/AUTHORIZATION_MATRIX.md` | The Diji BP row (still `employee_bp_assignments`, a dropped table) is replaced by the derived-BP model. |
| `docs/BAMBOOHR_CLIENT_MANAGER_BP_MAPPING.md` §6/§9 | "Stopped short of an automatic tier-2 grant" and open question #1 are marked **resolved 2026-09-02** per §1. |
| `docs/ROLE_RELATIONSHIP_ARCHITECTURE.md` | The "no BambooHR field produces a BP/CM relationship" and open question #2 are marked **resolved 2026-09-02** per §1. |
| `docs/DERIVED_ACCESS_IMPLEMENTATION.md` / `docs/DERIVED_ACCESS_REMEDIATION.md` | "Dev only / UAT & Prod need separate authorisation" — that authorisation is this document (§1) plus the staged runbook (§5). |
| `docs/ENVIRONMENT_RELEASES.md` | Records verified schema state and the rollout progress; must be updated as each environment is activated. |
| `docs/TECHNICAL_HANDOVER.md`, `docs/RELEASE_NOTES.md`, `docs/HANDOVER_EMAIL.md` (unmerged branches) | Update to the final verified state once UAT + Production activation is complete. |
