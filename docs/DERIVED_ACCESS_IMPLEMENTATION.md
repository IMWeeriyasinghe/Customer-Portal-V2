# Automatic Business Partner & Client Manager Access — Implementation Record (Dev only)

**Branch:** `feat/derived-access-bp-cm` (off `master`).
**Scope:** local Development codebase + local Development databases only. **Nothing deployed.** No live BambooHR write. No Azure/Entra change. Migration head moves `2f7a3e8f2f3b → c1d2e3f4a5b6`.
**Status:** implementation + local verification complete. **Stops here for review before any Azure Dev deployment.**

> **Update 2026-09-02.** This record is historical (Dev-only). The feature has since been
> deployed to Dev, UAT and Production (all at `8688fe9`), is live in Dev, and the
> business owner has approved the rule **BambooHR "Reports To" == Portal Business Partner**
> and a rollout to UAT and Production. The authoritative model, per-environment flag state,
> staged activation runbook and rollback are now in **`docs/DERIVED_ACCESS_ROLLOUT.md`**.
> "UAT and Production remain out of scope / require separate authorisation" below is
> superseded by that document.

---

## 1. Executive summary

The approved hybrid model is implemented end-to-end in Dev:

- A new **materialised, provenance-bearing** table `derived_access_grants` holds automatic **Business Partner** (employee-level) and **Client Manager** (team-scoped) access.
- **Full reconciliation** runs as the last stage of a BambooHR sync (`reconcile_derived_access_stage`), with dry-run support.
- **Narrow, throttled reconciliation** runs on an authenticated request via `app/api/deps.py` when — and only when — the user is new, flagged, has an unconverted pre-assignment, or is stale past 24h. Ordinary API calls do nothing.
- `compute_scope()` reads active grants additively: BP adds **employees only** (never their client, co-workers, or a hidden second client); CM adds the client as **`TEAM_SCOPED`** and exactly the junction-linked current employees (never client-wide, never a whole-client fallback).
- **Durable admin suppression** (`derived_access_suppressions`) removes effective access and survives the next sync until explicitly lifted.
- Identity hardening: `entra_object_id` is the anchor; a changed verified email is now applied + audited + triggers re-reconcile; blank/ambiguous email **fails closed** (derives nothing, revokes existing).
- Pre-assignment conversion now also runs for **existing** users, records `converted_at`/`converted_user_id`, emits `preassignment.convert`, and cannot be silently re-armed (explicit reopen required). Only `mode=ADD` is honoured.

**Verification:** backend `581 passed` (534 pre-existing + 47 new); frontend `tsc`, `eslint`, `vitest 150 passed`, `next build` all clean; migration upgrade/downgrade/re-upgrade rehearsed clean on copies of both `dev.db` and `data/dev-live.db`; dry-run reconciliation against `data/dev-live.db` wrote **zero** rows and produced an accurate proposed-change report.

---

## 2. Final architecture

```
Sign-in (Entra) ─► get_current_user (deps.py)
        │  validate token · resolve oid · resolve verified email
        ▼
get_or_provision_user (provisioning.py)
        │  oid match ─► refresh identity (email change ⇒ audit + needs_derived_reconcile)
        │  new user  ─► create row
        │  BOTH      ─► _maybe_convert_preassignment (PENDING/APPROVED, once, audited, mode=ADD only)
        ▼
_maybe_reconcile_derived_access (deps.py)   [only if _should_reconcile_derived_access]
        │  reconcile_user() ─► diff desired vs existing derived grants
        │      · blank email      ⇒ revoke all, skip
        │      · ambiguous email  ⇒ revoke all, audit reconciliation_failed, skip
        │      · suppressed key   ⇒ never (re)create; revoke if active
        │  commit; set derived_access_reconciled_at; clear needs_derived_reconcile
        │  (exception ⇒ rollback + audit; login never 500s)
        ▼
per request: get_scope ─► compute_scope(effective_user)
        │  ... existing UserClientAssignment logic ...
        └─ _apply_derived_grants():
              CM grant  ⇒ +client (TEAM_SCOPED) + _bamboo_client_manager_employee_ids() [live junctions]
              BP grant  ⇒ +employee ids ONLY; derived_business_partner=True

BambooHR sync (orchestrator.py, LIVE or DRY_RUN)
        └─ (last stage) reconcile_derived_access_stage ─► reconcile_all()
              group source emails (Employee.manager_email ∪ client_managers.manager_email_normalized)
              resolve to users; skip ambiguous/blank/unmatched; upsert/verify/revoke; respect suppressions
```

Rationale for hybrid (vs pure per-request or login-only): provenance + independent revocability + auditability, membership stays live (employee moves reflected instantly), the heavy grouping is amortised into the 6-hourly sync, and users who never log in still get their stale grants closed by the sync.

---

## 3. Schema & migration changes

Migration `database/migrations/versions/c1d2e3f4a5b6_add_derived_access_and_preassignment_provenance.py` (revises `2f7a3e8f2f3b`). **Additive only**; `downgrade()` drops the two tables and the added columns (batch mode for SQLite FK-safety).

**`derived_access_grants`** (new): `id` PK, `created_at`/`updated_at`, `user_id` FK→users (indexed), `entra_object_id` String(64) (indexed, denormalised binding), `kind` (`BUSINESS_PARTNER`|`CLIENT_MANAGER`), `client_id` Uuid **(not FK — survives churn)**, `employee_id` Uuid **(not FK — survives purge)**, `manager_scope` (`TEAM_SCOPED` for CM), `status` (`ACTIVE`|`REVOKED`, default ACTIVE), `source` (`BAMBOOHR_REPORTS_TO`|`BAMBOOHR_CLIENT_DETAILS`), `source_key` String(320) **unique** (`derived:bp:{user_id}:{employee_id}` / `derived:cm:{user_id}:{client_id}`), `first_derived_at`, `last_verified_at`, `revoked_at`.

**`derived_access_suppressions`** (new): `id` PK, timestamps, `suppression_key` String(320) **unique** (== the grant `source_key`), `kind`, `user_id`/`client_id`/`employee_id` (nullable), `is_active` (default true), `reason` String(512), `suppressed_by_user_id` FK→users, `suppressed_at`, `expires_at` (nullable), `lifted_by_user_id` (nullable), `lifted_at` (nullable).

**`portal_preassignments`** +`mode` String(16) default `'ADD'`, +`converted_at`, +`converted_user_id` FK→users, +`source` String(32) default `'ADMIN'`.

**`users`** +`derived_access_reconciled_at` DateTime (nullable — NULL ⇒ never reconciled), +`needs_derived_reconcile` Boolean default false.

ORM: `app/models/derived_access.py` (new), edits to `app/models/user.py`, `app/models/preassignment.py`, `app/models/__init__.py`.

---

## 4. Authentication / provisioning changes (`app/services/provisioning.py`, `app/api/deps.py`)

- **`_refresh_identity()`** (new): a verified token email that differs from the stored `email_normalized` is applied in place (entra_object_id untouched), audited as `identity.email_updated` (`old_/new_email_normalized`), and sets `needs_derived_reconcile=True` so grants are re-evaluated under the new identity — **never blindly re-keyed** (grant `source_key` is `user_id`-based, so re-derivation handles it). `display_name` stays backfill-only. Blank never overwrites.
- **`_maybe_convert_preassignment()`** (extracted): runs for **new and existing** users; matches `email_normalized` + `status IN (PENDING, APPROVED)`; converts once; sets `status=CONVERTED`, `converted_at`, `converted_user_id`; emits `preassignment.convert`. A `mode` other than `ADD` does not convert (audited as skipped). `_activate_preassignment` still hard-codes `CLIENT_WIDE` for a `CLIENT_MANAGER` pre-assignment (deliberate admin intent) — a *derived* CM is always `TEAM_SCOPED` and comes from the reconciler, never here.
- Duplicate-normalised-email across two oids: unchanged behaviour (allowed, `identity.duplicate_email_detected` audit), now written non-committing and flushed by the single commit.
- **`_maybe_reconcile_derived_access()`** (deps.py, new): guarded by `_should_reconcile_derived_access()`; on success commits + stamps `derived_access_reconciled_at` + clears the flag; on exception rolls back, logs, best-effort `derived_access.reconciliation_failed` audit, and **never raises** (a bad reconcile can't turn a valid login into a 500). Called from both the dev-header and bearer-token return paths of `get_current_user`.
- `_should_reconcile_derived_access()`: true iff `derived_access_reconciled_at IS NULL` OR `needs_derived_reconcile` OR last reconcile older than `DERIVED_ACCESS_STALE_AFTER` (24h) OR an unconverted matching pre-assignment exists. Nothing else. A no-change repeat login does zero writes and zero audit events (proven by `test_recon_does_not_write_or_re_audit_on_a_no_change_repeat_login`).

---

## 5. Pre-assignment changes (`app/repositories/preassignments.py`, `app/api/v1/admin.py`, schemas)

- `create_preassignment()`: accepts `mode`, `source`, `reopen`. **Refuses** to reset a `CONVERTED` row to `PENDING` unless `reopen=True` — raises `PreassignmentAlreadyConvertedError` → endpoint returns **409**. Clears `converted_at`/`converted_user_id` on a legitimate re-create/reopen.
- `update_preassignment_status()`: `PENDING` clears conversion provenance (the explicit reopen path).
- `POST /admin/preassignments`: rejects `mode ∉ {ADD}` with 400; audits `mode` in `preassignment.create`.
- `PATCH /admin/preassignments/{id}`: now also accepts `PENDING` → audited as `preassignment.reopen`.
- Existing valid behaviour for `CLIENT_USER` / `CLIENT_MANAGER` / `DIJI_CS` / `PORTAL_ADMIN` pre-assignments is unchanged. `DIJI_BP` remains rejected — Business Partner is now derived, never pre-assigned.

---

## 6. Business Partner derivation

- **Source:** `Employee.manager_email` (BambooHR "Reports To" / `supervisorEId` two-step resolution — unchanged upstream). Matched case-insensitively against `User.email_normalized`.
- **Desired set:** employees with a non-blank `manager_email == caller's normalized email` AND `status = Active` OR `employment_lifecycle_state = FUTURE_STARTER` (inactive/terminated employees never produce a grant).
- **Grant:** `kind=BUSINESS_PARTNER`, `employee_id` set, `client_id` NULL, `manager_scope` NULL, `source=BAMBOOHR_REPORTS_TO`.
- **Scope effect (`_apply_derived_grants`):** `visible_employee_ids.add(employee_id)` and `derived_business_partner=True`. **No** `visible_client_ids` add, **no** co-workers, **no** hidden second-client exposure. A pure BP's `/staff` list shows exactly their reports with blank client columns; `/staff/{id}` detail shows the person with `client_relationships: []`.

---

## 7. Client Manager derivation

- **Source:** `client_managers` (BambooHR Client Details, keyed by `(client_id, manager_email_normalized)`) joined through `employee_client_assignment_managers` (`is_current`) to `employee_client_assignments` (`status=CURRENT`). Matched by normalised email.
- **Desired set:** distinct `client_id`s where the caller's email is an **active** client manager with **≥1 current junction to a current assignment**, minus `internal_bench`/`needs_review` clients.
- **Grant:** `kind=CLIENT_MANAGER`, `client_id` set, `manager_scope=TEAM_SCOPED` (always — never `CLIENT_WIDE`), `source=BAMBOOHR_CLIENT_DETAILS`.
- **Scope effect:** appends `ClientRelationship(client_id, CLIENT_MANAGER, TEAM_SCOPED, source="DERIVED_BAMBOOHR")`, adds the client to `visible_client_ids`, and unions in `_bamboo_client_manager_employee_ids(...)` — the **existing** live junction resolver, so an employee moving in/out of the manager's team is reflected on the next request with no reconcile. Zero junctions ⇒ zero employees (client visible, roster empty), never a whole-client fallback. Cross-client leakage is impossible (`ClientManager.client_id == client_id` filter).

---

## 8. Identity safety controls

| Control | Behaviour | Evidence |
|---|---|---|
| Anchor | `entra_object_id`, never email, keys a returning user | `provisioning.get_or_provision_user` |
| Discovery only | Normalised verified email used only to *find* source relationships | `derived_access._desired_*` |
| Case-insensitive | `func.lower(...) == email_normalized` | `test_email_matching_is_case_insensitive` |
| Blank email | Derives nothing; revokes existing derived grants | `test_blank_email_never_grants_and_revokes_existing` |
| Ambiguous email (≥2 users w/ oid) | Fail closed: derive nothing, revoke existing, `derived_access.reconciliation_failed` | `test_ambiguous_normalized_email_fails_closed_and_is_audited` |
| Two oids, same email | Neither receives automatic access | `test_two_oids_same_email_do_not_both_receive_automatic_access` |
| Verified email change | Old grants closed, new grants opened, `identity.email_updated` audited | `test_email_change_reconciles_old_access_closed_new_access_opened` |
| Recycled email | New person's grants are their own `user_id`-keyed rows; the shared address is now ambiguous ⇒ both fail closed | `test_recycled_email_does_not_transfer_old_grants_to_the_new_person` |
| Binding evidence | `entra_object_id` denormalised onto every grant; re-asserted on verify | `DerivedAccessGrant.entra_object_id` |
| Names | Never used as a key anywhere | (no name comparison in `derived_access.py`) |

---

## 9. Suppression behaviour

- `POST /admin/derived-access-suppressions {source_key, reason[, expires_at]}` — reason **required** (400 if blank); creates/reactivates the suppression, immediately **revokes** the matching active grant, audits `derived_access.suppress`.
- While active (`is_active` and not past `expires_at`) the reconciler **never (re)creates** that `source_key` and revokes it if somehow active — so **the next full sync does not bring it back**.
- `PATCH /admin/derived-access-suppressions/{id} {is_active:false}` — lifts it, audits `derived_access.unsuppress`, then **re-runs `reconcile_user` for the affected user** so still-valid source access is re-derived.
- Suppression is a separate table — BambooHR-synced source data is never edited to express an exception.
- Evidence: `test_suppression_blocks_creation_and_revokes_active_grant`, `test_next_full_sync_does_not_recreate_a_suppressed_grant`, `test_lifting_a_suppression_lets_valid_access_be_re_derived`, `test_admin_can_suppress_a_grant_and_it_removes_effective_access`.

---

## 10. Scope & endpoint enforcement

- Single choke point: `compute_scope()` → `_apply_derived_grants()`. Every scoped endpoint (`/me`, `/staff*`, `/staff/{id}/photo|leave-balances|leave-requests`, `/leave/*`) consumes `scope.visible_client_ids` / `visible_employee_ids` / `can_see_employee` via `get_scope`, so derived access flows through automatically — including under **View-As** (`get_effective_user`), proven by `test_view_as_applies_the_targets_derived_scope`.
- `/dashboard` and `/calendar` stay `get_current_user`-only **by design** (portal-wide editorial / public holidays — no PII); `/me` counts derive from the effective server scope.
- Out-of-scope vs unknown id: still identical `404`.
- Internal-bench / needs-review exclusion is applied to derived CM clients (defence in depth on top of the reconciler already excluding them).
- Admin derived-access endpoints require `require_portal_admin` (+ `require_no_active_view_as` on writes); non-admin → `403` (`test_admin_derived_access_endpoints_reject_non_admin`).

---

## 11. Admin API & UI changes

**API (`app/api/v1/admin.py`, `app/schemas/admin.py`):**
- `GET /admin/derived-access-grants[?user_id=&include_revoked=]`
- `AdminUserDetailOut` gains `derived_grants[]` (with `client_name`/`employee_display_name`/`suppressed`) and `suppressions[]` (with `suppressed_by_label`)
- `POST /admin/derived-access-suppressions`, `PATCH /admin/derived-access-suppressions/{id}` (lift)
- `POST /admin/users/{id}/reconcile-derived-access` → runs the narrow reconcile, returns a `ReconcileUserResultOut`

**UI (`apps/web/components/AdminView.tsx`, `lib/api.ts`):**
- Expanded user row now shows a **Derived access (BambooHR)** list: per grant — `Business Partner → <employee>` / `Client Manager → <client> (TEAM_SCOPED)`, status, `suppressed`, last-verified date, and a **Suppress** (prompts for a required reason) / **Lift suppression** button; plus a **Reconcile now** button.
- Direct grants and derived grants are visually separate (`SourceBadge` on relationships; a distinct section for derived).
- "Diji BP" → **"Business Partner"** everywhere user-facing (`AdminView.tsx`, `shell/UserMenu.tsx`, `DashboardView.tsx` comment, `lib/api.ts` comment). `StaffTable.tsx` already said "Business Partner".
- Admin cannot turn a derived CM into client-wide from the UI (no such control; the grant is always `TEAM_SCOPED`).

---

## 12. Audit events

Added: `identity.email_updated`, `preassignment.convert`, `preassignment.reopen`, `derived_access.create`, `derived_access.reactivate`, `derived_access.revoke` (with `reason`: `suppressed` | `source_relationship_gone`), `derived_access.suppress`, `derived_access.unsuppress`, `derived_access.reconciliation_failed` (`reason`: `ambiguous_identity` | `exception`). `derived_access.verify` is emitted **once per full pass** only when nothing else changed (kept quiet otherwise). Details carry `source_key`, `kind`, `source`, `client_id`/`employee_id`, `reason` — never tokens/secrets.
Non-committing audit writes inside the reconciler/provisioning compose within the caller's transaction (deps commit / orchestrator commit-or-rollback / admin endpoint commit).

---

## 13. Tests added (all pass)

| File | Count | Covers |
|---|---|---|
| `apps/api/tests/test_derived_access_reconcile.py` | 22 | BP derive (case-insensitive, all-reports, inactive excluded); CM derive (team-scoped, no-junction, bench excluded); BP+CM combined; blank/ambiguous/duplicate-oid/email-change/recycled-email; suppression (blocks, survives sync, lift re-derives); idempotency (narrow + full); soft-revoke-not-delete; dry-run zero-write + accurate report; unmatched/ambiguous source-identity reporting |
| `apps/api/tests/authorization/test_derived_access_scope.py` | 14 | BP = reports only / no co-workers / no client / hides 2nd relationship; derived CM team-scoped / junction-limited / no cross-client / zero-junction; revoked grant contributes nothing; `/me` `is_business_partner` + `DERIVED_BAMBOOHR` source; `/staff`+`/leave`+`/photo` scoped by a BP grant (404 for out-of-scope); View-As applies target's derived scope; admin endpoints reject non-admin; suppress removes effective access |
| `apps/api/tests/test_derived_access_login.py` | 7 | new user → empty; new BP → immediate scope on first login; new CM → immediate team scope; existing user picks up a later pre-assignment; converted-not-twice / cannot re-arm; no-change repeat login writes nothing; inactive user rejected before reconcile |
| `apps/api/tests/integration/test_sync_derived_access.py` | 4 | full sync creates BP+CM grants (CM team-scoped); idempotent; dry-run reports proposals + writes nothing; Reports-To change revokes old BP + derives new BP, CM untouched |
| `apps/api/tests/test_get_current_user.py` (updated) | 1 | stale-email test rewritten for the new "apply + audit + flag" behaviour |

Maps to the 47 required scenarios: authentication/provisioning 1–8, Business Partner 9–15, Client Manager 16–22, identity safety 23–28, suppression 29–32, reconciliation behaviour 33–38, endpoint enforcement 39–47.

---

## 14. Migration rehearsal results

`alembic current` before: `2f7a3e8f2f3b`. Single head after: `c1d2e3f4a5b6`.

On disposable copies of **both** `dev.db` and `data/dev-live.db`:
- `upgrade head` → OK (`2f7a3e8f2f3b -> c1d2e3f4a5b6`)
- `downgrade -1` → OK (`c1d2e3f4a5b6 -> 2f7a3e8f2f3b`)
- `upgrade head` again → OK

Then applied for real to `apps/api/dev.db` and `apps/api/data/dev-live.db` — both now at `c1d2e3f4a5b6`. Fresh timestamped backups written (`dev.db.bak-derived-access-20260828`, `data/dev-live.db.bak-derived-access-20260828`); **no existing backup touched**.

---

## 15. Local dry-run reconciliation results (`data/dev-live.db`)

Counts **identical before and after** the dry run (zero-write proof):

| Metric | Before | After |
|---|---|---|
| `users` | 2 | 2 |
| `employees` with non-blank `manager_email` | 317 | 317 |
| active `client_managers` with an email | 195 | 195 |
| `derived_access_grants` | 0 | 0 |
| `derived_access_suppressions` | 0 | 0 |

Dry-run report: `status=dry_run`, `users_reconciled=0`, `created=0`, `reactivated=0`, `verified=0`, `revoked=0`, `suppressed_respected=0`, `ambiguous_identities_skipped=[]`, `blank_email_identities_skipped=0`, `errors=[]`, `unmatched_source_identities` = **≈195 distinct normalised emails** (BambooHR manager/BP identities present in the synced source with no portal `users` row yet — expected, since this synthetic DB has only 2 portal users). A handful of those ≈195 entries are compound strings (e.g. two addresses joined by `|`, `;`, `&`, `,`) that BambooHR Client Details multi-manager parsing did not fully split upstream — see §18.

No live sync, no `--live`, no writes. `enable_bamboo_sync_writes` / scheduler config untouched.

---

## 16. Files changed

**New:** `apps/api/app/models/derived_access.py`, `apps/api/app/repositories/derived_access.py`, `apps/api/app/services/derived_access.py`, `database/migrations/versions/c1d2e3f4a5b6_*.py`, `apps/api/tests/test_derived_access_reconcile.py`, `apps/api/tests/test_derived_access_login.py`, `apps/api/tests/authorization/test_derived_access_scope.py`, `apps/api/tests/integration/test_sync_derived_access.py`, this doc.

**Modified (backend):** `app/api/deps.py` (throttled narrow reconcile), `app/services/provisioning.py` (identity refresh, pre-assignment refactor), `app/services/scope.py` (`_apply_derived_grants`, `ClientRelationship.source`, `Scope.derived_business_partner`), `app/api/v1/admin.py` + `app/schemas/admin.py` (derived-access endpoints, pre-assignment mode/reopen), `app/api/v1/me.py` + `app/schemas/me.py` (`is_business_partner`, relationship `source`), `app/models/user.py`, `app/models/preassignment.py`, `app/models/__init__.py`, `app/repositories/preassignments.py`, `app/services/sync/stages.py` + `app/services/sync/orchestrator.py` (final reconcile stage), `tests/test_get_current_user.py`.

**Modified (frontend):** `lib/api.ts` (types + api methods), `components/AdminView.tsx` (derived-access panel, rename), `components/shell/UserMenu.tsx` + `components/DashboardView.tsx` (rename), 6 `__tests__/*.tsx` fixtures (new required `Me`/`AdminUserDetail` fields).

**Not touched by this work (pre-existing local changes):** `infra/resources.bicep`, `docs/PROD_DEPLOYMENT_*`, `infra/*.prod.*`.

---

## 17. Commands executed (local, read-or-dev only)

- `git checkout -b feat/derived-access-bp-cm`
- `alembic upgrade head` / `downgrade -1` on `$TEMP` copies of `dev.db` and `data/dev-live.db`; then `alembic upgrade head` on the real `dev.db` and (`DATABASE_URL=sqlite:///./data/dev-live.db`) `data/dev-live.db`
- `cp dev.db dev.db.bak-derived-access-20260828`, `cp data/dev-live.db data/dev-live.db.bak-derived-access-20260828`
- `python -m pytest -q` (full: 581 passed) and per-module runs
- `python -m ruff check <changed files>` (+ `--fix` for import sort / unused imports)
- one-off `reconcile_all(dry_run=True)` script against `data/dev-live.db` with `db.rollback()`
- `apps/web`: `npx tsc --noEmit`, `npx eslint`, `npx vitest run` (150 passed), `npx next build`

No `--live` BambooHR sync, no Azure CLI mutation, no Entra change, no secrets printed.

---

## 18. Known limitations

1. **Compound manager emails.** Some `client_managers.manager_email_normalized` values in the older synced `dev-live.db` are two addresses joined by `|`/`;`/`&`/`,` (upstream multi-manager parsing gap). The reconciler treats the whole string as one identity, so it never matches a single user — it lands in `unmatched_source_identities` (fail-closed, no wrong grant). A future improvement: split these in `client_manager_parsing.py` or normalise in `_desired_cm_client_ids`.
2. **Deployed Azure SQL not verified.** All DB work is local SQLite. Batch-mode downgrade and the plain-`Uuid` (non-FK) `client_id`/`employee_id` columns are chosen for Azure SQL portability but have not been exercised there.
3. **Business Partner "co-workers" only via `_desired_bp_employee_ids`.** A BP sees exactly the employees whose `manager_email` matches. If BambooHR Reports-To data is itself wrong for an employee, the BP inherits that error (same trust boundary as every other BambooHR-sourced field).
4. **Narrow-reconcile staleness window is 24h.** A source change for a user who does not log in is reflected at the next 6-hourly full sync, or within 24h of their next login — not real-time. Configurable via `DERIVED_ACCESS_STALE_AFTER`.
5. **`REPLACE`/`RESTRICT` pre-assignment modes** are schema-present but **not implemented** (rejected at the API). No deny/restrict primitive exists yet.
6. **`derived_access.verify` audit** is intentionally a single summary row per quiet full pass, not per-grant — chosen to avoid audit noise; a per-grant verify trail would need a separate design.

---

## 19. Remaining risks

| Risk | Severity | Mitigation in place |
|---|---|---|
| An Entra tenant with recycled/duplicated UPNs could, in a race between two logins, briefly see one grant before the second login marks the email ambiguous | Low | Ambiguity is re-checked on every reconcile; the next full sync closes it; audited |
| A very large real directory makes `reconcile_all` slow (it calls `reconcile_user` per matched identity) | Low–Med | Runs only in the 6-hourly sync, off the request path; per-user queries are small + indexed; dry-run first |
| `client_id`/`employee_id` are not FKs — an orphaned id could linger if the reconciler never runs again for that user | Low | `compute_scope` yields nothing for an unresolvable id (404); the next reconcile revokes it; not a disclosure risk |
| Admin suppression of a `source_key` that has no grant yet is allowed (pre-emptive) — `kind` stored as `"UNKNOWN"` until a grant appears | Low | Functional (still blocks); cosmetic only |
| Login-path `reconcile_user` commit failure | Low | Wrapped: rollback + audit + never raises; user keeps prior grants |

No frontend-only enforcement introduced. No over-broad union (BP is employee-only; CM is team-scoped). No cross-client disclosure path found in review or tests.

---

## 20. Azure Dev deployment plan (NOT executed — for review)

1. **Merge** `feat/derived-access-bp-cm` to the deploy branch after this review.
2. **Migration on Azure SQL (dev):** take a DB backup/snapshot; `alembic upgrade head` against `app-dt-next-customer-portal-*-dev`'s Azure SQL (additive: 2 new tables + 4 nullable/defaulted columns; expected near-instant, no data movement). Confirm single head `c1d2e3f4a5b6` and a `downgrade -1`/`upgrade head` rehearsal on a **copy** first.
3. **Deploy API + Web** to Azure Dev with the code as-is. The scope branches read `derived_access_grants` (empty ⇒ no behaviour change) and the sync stage is behind the existing sync-write safety controls, so deploying is inert until step 5.
4. **Post-deploy smoke:** `GET /api/v1/config` unchanged; a Portal Admin `GET /api/v1/admin/derived-access-grants` returns `[]`; a normal sign-in still works and (first request) runs one narrow reconcile that finds nothing.
5. **First controlled reconciliation:** run **one `--dry-run` full sync** against Azure Dev; review the proposed created/revoked/ambiguous/unmatched report with the owner. Only then authorise **one LIVE full sync** to materialise grants. Verify a known real Client Manager and a known real Reports-To manager get exactly the expected scope (and nobody else does) via `/me` and `/staff`.
6. **Rollback:** disable the reconcile stage (revert the orchestrator wiring) and/or `alembic downgrade -1` (drops the tables; derived grants are all re-derivable from BambooHR, so data loss is acceptable). Direct grants, pre-assignments and `compute_scope`'s existing logic are unaffected.

**Do not** proceed past step 2 without explicit approval. No UAT/Prod work in this plan.

---

## 21. Exact approvals required before Azure work

1. **Approve Azure Dev deployment** of branch `feat/derived-access-bp-cm` (code only, behaviourally inert until a sync runs).
2. **Approve the Azure SQL (Dev) migration** `c1d2e3f4a5b6` (additive; backup-first; rehearsed on a copy).
3. **Approve the first controlled `--dry-run` full sync** against Azure Dev, and separately **approve the first LIVE full sync** after reviewing the dry-run's proposed-grant report.

UAT and Production remain out of scope and require their own separate authorisations later.
