# Derived Access — Remediation Pass (deployment-safety, identity fail-closed, parsing)

**Branch:** `feat/derived-access-bp-cm`. Local Dev only. **Nothing deployed. No Azure SQL / Entra / infra change. No live BambooHR sync.**
Migration head: `2f7a3e8f2f3b → c1d2e3f4a5b6 → c2d3e4f5a6b7` (single head).

> **Update 2026-09-02.** Historical (Dev-only) record. The feature is now deployed to all
> three environments (`8688fe9`, head `e2f3a4b5c6d7`), live in Dev, and approved for a UAT +
> Production rollout. The "UAT and Production are out of scope and need their own separate
> authorisations later" statement in §19 is superseded by **`docs/DERIVED_ACCESS_ROLLOUT.md`**,
> which carries the approved model, per-environment flag state and the staged runbook.

---

## 1. Executive summary

Six remediation items from the pre-deployment review are done and locally verified:

1. **Three independent, default-OFF kill switches** now gate every activation path (`DERIVED_ACCESS_READ_ENABLED`, `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED`, `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED`). With all three off, deploying the code changes **nothing**: `compute_scope()` ignores derived grants, login never reconciles, and the sync's derived-access stage reports `disabled`.
2. **Identity-sensitive reconciliation fails closed** via a per-user quarantine (`users.derived_access_quarantined_at`). A verified-email change, duplicate normalized email, ambiguous identity or Entra-binding mismatch quarantines the user: `compute_scope()` then ignores **all** their derived grants (direct grants untouched) until a clean reconciliation clears it. A transient infrastructure error on a stable identity does **not** quarantine (short grace period, audited, retried).
3. **Compound Client Manager emails fixed at the parser** — `|` added to the delimiter set (`,;&|` + newline); an email-field fragment that isn't shaped like one address is dropped and reported, never split-and-guessed. The reconciler independently skips and **counts** any still-malformed stored value (`malformed_source_identities_skipped`).
4. **Representative local dry run** produced against an isolated copy of `data/dev-live.db` with seeded test identities: 55 BP + 1 CM proposed grants, 1 suppression respected, 1 ambiguous skipped, 10 malformed skipped, 186 unmatched, **zero writes**.
5. **Future-starter policy confirmed** to already match the approved rule (BP may see a future starter; no leave before start; no CM visibility without a CURRENT assignment); explicit tests added.
6. **Read-only orphan diagnostics** added (`GET /admin/derived-access/orphans` + `find_orphaned_derived_access()`), plus an always-available diagnostic dry-run endpoint (`GET /admin/derived-access/dry-run`).

**Verification:** backend `pytest` **613 passed** (581 prior + 32 remediation) plus a final full run; ruff clean on every changed `app/` and new test file; migration `c2d3e4f5a6b7` rehearsed upgrade→downgrade→upgrade clean on copies of both local DBs and applied locally; frontend `tsc` + `eslint` clean, `vitest` **150 passed**, `next build` clean (with a valid https API origin).

---

## 2. Exact issues corrected

| # | Issue (from review) | Fix |
|---|---|---|
| 1 | "Behaviourally inert" claim was false — login reconcile, `reconciled_at IS NULL` grants, the scheduled sync stage, and `compute_scope` all activated derived access on deploy | Three default-off flags; each path checks its own flag; `/api/v1/config` exposes all three |
| 2 | Reconciliation failure let login continue on prior derived grants even when the trigger was identity-sensitive | Quarantine column + `_fail_closed()` in `reconcile_user`; `_apply_derived_grants()` returns early while quarantined; provisioning sets it at the identity event; failure-classification table (§6) |
| 3 | Compound `client_managers.manager_email_normalized` (`a | b`, `a; b`, `a & b`) became unmatched | `|` added to `_SPLIT_RE`; non-`@` fragments dropped+reported in the parser; reconciler `_is_malformed_email()` skip+count |
| 4 | Local dry run proved rollback but not derivation (only 2 users in `dev-live.db`) | Isolated-copy dry run with seeded identities matching real source relationships (§11) |
| 5 | Future-starter BP visibility unconfirmed against policy | Confirmed already-correct; 2 explicit tests added |
| 6 | No way to see grants that can never take effect | Orphan diagnostics endpoint + service function |

---

## 3. Feature flags and default values

`app/core/config.py` (`Settings`), env-var names in caps:

| Flag | Default | Effect when **False** |
|---|---|---|
| `derived_access_read_enabled` / `DERIVED_ACCESS_READ_ENABLED` | `False` | `compute_scope()` ignores every derived grant. Direct/admin/pre-assignment/Portal-Admin/Diji-CS/Client-User access unchanged. `/api/v1/me` never reports `is_business_partner` or a `DERIVED_BAMBOOHR` relationship. Admin can still list stored grants; each is marked `applied:false, not_applied_reason:"read_disabled"`. |
| `derived_access_login_reconcile_enabled` / `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED` | `False` | `get_current_user` never calls `reconcile_user()`. No derived grant is created/reactivated/verified/revoked on a login or any authenticated request. Pre-assignment conversion (separate) still runs. Identity quarantine set by provisioning still stands. |
| `derived_access_sync_reconcile_enabled` / `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | `False` | A scheduled or manual LIVE/DRY sync skips the materialised derived-access stage: `step_results["derived_access"] == {"status": "disabled"}`. Employee/client/assignment/leave sync unchanged. Also gates the non-dry-run admin single-user reconcile (403 otherwise). |

None is inherited from `enable_bamboo_sync_writes` or each other (`test_flags_are_not_inherited_from_sync_writes`). All three surface in `GET /api/v1/config` (non-sensitive booleans) and the frontend `PublicConfig` type.

**Enablement sequence** (documented in `config.py` and §18): deploy all-false → explicit dry run → `SYNC` (one controlled materialisation) → `READ` (scope honours grants) → `LOGIN` (per-login narrow reconcile).

---

## 4. Proof the deployment is inert with flags off

- `test_all_three_flags_default_off`, `test_flags_are_not_inherited_from_sync_writes`, `test_public_config_exposes_the_flags` — defaults.
- `test_read_disabled_makes_compute_scope_ignore_derived_grants` — an ACTIVE BP grant yields `visible_employee_ids == set()`, `derived_business_partner is False`.
- `test_read_disabled_leaves_direct_grants_working` — a direct `CLIENT_USER` grant still resolves fully.
- `test_login_reconcile_disabled_creates_no_derived_grants` — a real signed-token login with a matching `manager_email` creates **0** grants; provisioning still runs.
- `test_sync_reconcile_disabled_skips_the_stage` — `run_full_sync` LIVE returns `derived_access: {"status": "disabled"}`, `employees.created == 1`, `DerivedAccessGrant` count `0`.
- Migration is additive (2 tables + nullable/defaulted columns); an un-flagged deploy touches no existing row.

---

## 5. Identity fail-closed / quarantine design

- **New column** `users.derived_access_quarantined_at` (nullable `DateTime`, migration `c2d3e4f5a6b7`).
- **Set by:**
  - `provisioning._refresh_identity()` when the verified token email differs from the stored one (identity-sensitive) — alongside `identity.email_updated` audit and `needs_derived_reconcile=True`.
  - `provisioning.get_or_provision_user()` when a new user's normalized email collides with another oid — quarantines **both** users; `identity.duplicate_email_detected` audit.
  - `derived_access.reconcile_user()` `_fail_closed()` for `blank_email`, `ambiguous_identity`, `entra_binding_mismatch` — revokes all active grants for that user, writes `derived_access.reconciliation_failed` with the reason, sets the column.
- **Cleared by:** `reconcile_user()` only on a clean pass (`status == "ok"` — non-blank, unambiguous, no binding mismatch).
- **Enforced in:** `scope._apply_derived_grants()` — `if user.derived_access_quarantined_at is not None: return` (before any grant is read), **independent of** `derived_access_read_enabled`.
- Direct grants are never affected (`test_quarantine_leaves_direct_admin_grants_intact`).
- The quarantine write composes inside the request transaction: a transient reconcile exception rolls it back too — so a persisted quarantine only survives when it was set at the **actual identity event** (which commits in `get_or_provision_user` before the deps reconcile runs).

---

## 6. Failure classification (implemented + tested)

| Failure type | Result | Test |
|---|---|---|
| Verified email changed | Quarantine on login (provisioning); `compute_scope` ignores derived grants; audited; cleared on next clean reconcile | `test_verified_email_change_quarantines_derived_access_on_login` |
| Ambiguous normalized email | `reconcile_user` fails closed: revoke all + quarantine + `reconciliation_failed` | `test_ambiguous_identity_quarantines_and_fails_closed` |
| Duplicate normalized email (2 oids) | Both users quarantined at provisioning; reconcile also treats the email as ambiguous | `test_verified_email_change...`, `test_two_oids_same_email_do_not_both_receive_automatic_access` |
| Entra binding mismatch (grant bound to a different non-blank oid) | `reconcile_user` → `skipped_binding_mismatch`: revoke all + quarantine (never silent re-bind) | `test_entra_binding_mismatch_quarantines_immediately` |
| Blank / missing email | `skipped_blank_email`: revoke all + quarantine | `test_blank_email_quarantines` |
| Source proves relationship removed / reassigned | Soft-revoke the affected grant only; **no** quarantine; `status == "ok"` | `test_source_removal_soft_revokes_but_does_not_quarantine` |
| Transient DB/infra error, identity unchanged & previously valid | `deps` rolls back, keeps prior grants (grace), audits `reconciliation_failed` reason `exception`, retries next eligible request; **no** quarantine | `_maybe_reconcile_derived_access` except-branch (existing test `test_recon_does_not_write...` covers the no-op path) |
| New user whose reconciliation fails | No derived access (quarantine + zero grants) | `test_new_user_failed_reconcile_yields_no_derived_access` |

---

## 7. Compound-email root cause and exact affected counts

**Root cause.** `client_managers.manager_email_normalized` is written from the BambooHR Client Details "Manager email" free-text cell via `app/integrations/bamboo/client_manager_parsing.py::parse_client_managers`. Its splitter `_SPLIT_RE` handled `, ; &` and newline but **not `|`**. Real cells in this tenant use all four (`"a@x | b@x"`, `"a@x; b@x"`, `"a@x & b@x"`, `"a@x, b@x & c@x"`). Rows synced before the fix (and any `|` cell) were stored as one compound string, which never equals a single user's email → they surfaced as `unmatched_source_identities` in the first dry run.

**Delimiters (proven from the live dry-run data + legacy discovery doc):** `|`, `;`, `&`, `,`, newline/CRLF. A **comma can appear inside a "Last, First" display name** — handled by the pre-existing positional-pairing rule: a name-count that doesn't match the email-count is reported `ambiguous` and every name left blank, never split into guessed identities (`test_comma_inside_a_name_never_splits_into_two_manager_identities`). A comma inside an email address is invalid, so splitting the **email** field on comma is always safe.

**Exact affected counts** — on `data/dev-live.db` (local synced role-test DB), from `_source_emails()`:
- distinct usable normalised source emails: **~486** (317 employees-with-`manager_email` ∪ 195 active `client_managers`, de-duplicated)
- **`malformed_source_identities_skipped`: 10** distinct compound/invalid values (contain `|`, `;`, `&`, `,` or interior whitespace, or a bad `@` count)
- these 10 are now **explicitly reported and skipped** by the reconciler (fail-closed) instead of silently swelling `unmatched`.

A fresh sync with the fixed parser will split each of the 10 into its component `client_managers` rows (new `source_key`s); `_reconcile_stale_client_managers` then closes the old compound rows (not seen that run), self-healing without duplicating managers.

---

## 8. Parser changes and tests

`app/integrations/bamboo/client_manager_parsing.py`:
- `_SPLIT_RE = re.compile(r"[,;&|\r\n]+")` (was `[,;&\r\n]+`).
- Email fragments are validated up front: `fragment.count("@") == 1` → kept; otherwise dropped and appended to `ambiguous_values`. If that empties the email list, parsing falls back to the name field exactly as when the email field was blank.
- Positional name/phone pairing, email-identity precedence, and case-insensitive de-dup are unchanged.

Tests (`tests/test_client_manager_parsing.py`, +9): `|` delimiter; three managers via mixed `, & `; whitespace around every delimiter; duplicate address in a compound value; mixed-case dedup; one-valid-plus-one-invalid keeps only the valid; blank field → no manager; comma-in-name never splits; 2 names/2 emails pipe pair positionally. Plus `tests/test_derived_access_diagnostics.py::test_full_reconcile_skips_and_counts_malformed_client_manager_emails`.

---

## 9. Future-starter behaviour

Confirmed **already compliant** with the approved rule — no code change:
- `_desired_bp_employee_ids()` admits `employment_lifecycle_state == FUTURE_STARTER` → a BP may see a future-starter report (`test_business_partner_may_see_a_future_starter_report`).
- The employee keeps its `FUTURE_STARTER` classification (`StaffListItem.employment_lifecycle_state`, unchanged); `list_visible_employees` / `get_visible_employee` surface it distinctly, never as "Active".
- No leave rows are synced for a future starter (sync excludes them), so no leave before start date.
- `_desired_cm_client_ids()` requires `EmployeeClientAssignment.status == "CURRENT"` through the junction — a future starter has no CURRENT assignment, so it never creates CM visibility (`test_future_starter_never_creates_client_manager_visibility_without_a_current_assignment`).

No contradicting code or documentation was found.

---

## 10. Orphan diagnostics

`app/services/derived_access.py::find_orphaned_derived_access(db)` — read-only, never mutates. Returns `{count, sample[]}` for:
- `bp_grant_employee_missing` — ACTIVE BP grant whose `employee_id` isn't in `employees`
- `cm_grant_client_missing` — ACTIVE CM grant whose `client_id` isn't in `clients`
- `cm_grant_no_current_junction` — ACTIVE CM grant whose client exists but the manager has no current junction (reuses `_desired_cm_client_ids`)
- `suppression_without_grant` — active suppression whose `suppression_key` matches no grant row

Exposed at `GET /api/v1/admin/derived-access/orphans` (`require_portal_admin`). Tests: `tests/test_derived_access_diagnostics.py` (3) — including `test_orphaned_grants_never_provide_effective_access` (a ghost `employee_id` is in `visible_employee_ids` but `get_visible_employee` returns `None` → 404).

---

## 11. Representative local dry-run results

Isolated **copy** of `data/dev-live.db` (`$TEMP/representative-dryrun.db`) — the real synced DB was **not** modified; a fresh backup exists. Seeded 5 portal `User` rows bound to real source relationships + 1 suppression:

| Binding | Real source | Expected |
|---|---|---|
| BP user | a Reports-To email with **55** active direct reports | 55 BP grants proposed |
| CM user #1 | a Client Manager email, **1** junction-linked current employee, **suppressed** | 0 grants (suppression respected) |
| CM user #2 | a Client Manager email, **2** junction-linked current employees | 1 CM grant proposed (`TEAM_SCOPED`) |
| Ambiguous (×2 users) | one shared real source email | skipped |
| (unbound) | 186 real source emails with no portal user | reported unmatched |

Result:

```
BEFORE (users,grants,suppressions,audit_events,client_managers,employees) = (7, 0, 1, 185, 195, 332)
AFTER  (identical)                                                        = (7, 0, 1, 185, 195, 332)   ZERO-WRITE: True

status:                              dry_run
users_reconciled:                    5
proposed_created_total:              56   (55 Business Partner, 1 Client Manager · TEAM_SCOPED · 2 employees)
proposed_reactivations:              0
proposed_revocations:                0
suppressions_respected:              1
ambiguous_identities_skipped:        1
binding_mismatch_identities_skipped: 0
blank_email_identities_skipped:      0
malformed_source_identities_skipped: 10
unmatched_source_identities:         186
errors:                              []
```

Every proposed CM grant is `TEAM_SCOPED`; no client-wide grant is ever proposed. No PII is reproduced here — counts and roles only.

---

## 12. Complete test / build results

| Check | Result |
|---|---|
| `apps/api` `pytest -q` (full) | **613 passed**, 0 failed (final run: see below) |
| New remediation tests | 32 — `test_derived_access_flags.py` (9), `test_derived_access_quarantine.py` (8), `test_derived_access_diagnostics.py` (6), `test_client_manager_parsing.py` (+9) |
| authorization + integration subsets re-run | 385 passed |
| `ruff check` (changed `app/` + new tests) | clean (repo-baseline `UP007` in the two new migrations matches all 17 existing migrations) |
| `apps/web` `tsc --noEmit` | clean |
| `apps/web` `eslint` | clean |
| `apps/web` `vitest run` | **150 passed** (16 files) |
| `apps/web` `next build` | clean (valid https `NEXT_PUBLIC_API_BASE_URL`; the local-http guard from commit `c9079ec` is unrelated to this work) |

---

## 13. Migration rehearsal results

New migration `c2d3e4f5a6b7_add_user_derived_access_quarantine.py` (revises `c1d2e3f4a5b6`, additive, batch-mode downgrade for SQLite FK-safety).

- `alembic heads` → single: `c2d3e4f5a6b7`.
- Rehearsed on disposable copies of `dev.db` and `data/dev-live.db`: `upgrade head` → `downgrade -1` → `upgrade head`, no errors on either.
- Applied locally to `apps/api/dev.db` and `apps/api/data/dev-live.db` after the rehearsal (both now at `c2d3e4f5a6b7`). New timestamped backups written (`*.bak-pre-c2-20260828`); no existing backup touched.

---

## 14. Files changed (remediation pass)

**New:** `apps/api/app/*` — none new this pass (the 3 from the prior pass were edited). `database/migrations/versions/c2d3e4f5a6b7_*.py`; `apps/api/tests/test_derived_access_flags.py`, `test_derived_access_quarantine.py`, `test_derived_access_diagnostics.py`; this doc.

**Modified (backend):** `app/core/config.py` (3 flags), `app/services/scope.py` (`compute_scope(settings=)`, flag + quarantine gate in `_apply_derived_grants`), `app/services/derived_access.py` (quarantine set/clear, binding-mismatch, `_is_malformed_email`, `_source_emails` → `(usable, malformed)`, `FullReconcileResult` new counters, `find_orphaned_derived_access`), `app/api/deps.py` (LOGIN flag gate, grace-vs-quarantine comment), `app/services/provisioning.py` (quarantine on email-change / duplicate-email), `app/services/sync/orchestrator.py` (SYNC flag gate + `SyncInput.derived_access_reconcile_enabled`), `app/services/scheduler.py` + `app/api/v1/admin.py` + `scripts/live_bamboo_sync.py` (thread the sync flag), `app/api/v1/admin.py` (dry-run + orphans endpoints, `applied`/`not_applied_reason` on grant output, single-user reconcile `dry_run` param), `app/api/v1/public_config.py` + `app/schemas/admin.py` (flags in `/config`, grant-output fields), `app/integrations/bamboo/client_manager_parsing.py` (`|` + fragment validation), `app/models/user.py` (quarantine column).

**Modified (backend tests):** `tests/test_client_manager_parsing.py` (+9), `tests/test_get_current_user.py` (unchanged this pass — carries the prior-pass email-behaviour rewrite), `tests/authorization/test_derived_access_scope.py` / `tests/test_derived_access_login.py` / `tests/integration/test_sync_derived_access.py` (flag-enabling fixtures).

**Modified (frontend):** `lib/api.ts` (`PublicConfig` optional flags, `DerivedAccessGrant.applied`/`not_applied_reason`), `components/AdminView.tsx` (`applied` / `not applied: <reason>` badge).

---

## 15. Unrelated files preserved

**Not staged, not edited, not reset:** `infra/resources.bicep`, `docs/PROD_DEPLOYMENT_HANDOVER.md`, `docs/PROD_DEPLOYMENT_PLAN.md`, `infra/POST_DEPLOY_RBAC.prod.md`, `infra/main.prod.bicepparam`. Local DB files and `*.bak*` are not staged. No destructive git command was run.

---

## 16. Commit SHA

`3b08e9f0b72deea6d9cfd279b1e147765fc89bf0` on `feat/derived-access-bp-cm` (message: `feat(portal): add guarded derived BP and client manager access`). **Not merged. Not pushed.** (No remote push attempted — that requires separate authorisation.)

---

## 17. Remaining risks

| Risk | Severity | Note |
|---|---|---|
| Azure SQL never exercised | Low–Med | Migrations additive; batch-mode downgrade and plain-`Uuid` (non-FK) `client_id`/`employee_id` chosen for portability but only run on SQLite so far. Rehearse on an Azure Dev SQL copy in step 3 of §18. |
| 10 legacy compound `client_managers` rows in `dev-live.db` | Low | Now skipped+counted (fail-closed). A fresh sync with the fixed parser self-heals them (split + close-stale). |
| Quarantine on every verified-email change may be noisy for an org that rotates UPNs | Low | Fail-safe (hides derived access briefly, never grants wrongly). Cleared automatically on the next clean login reconcile once `LOGIN` is enabled; an admin `dry-run` / `reconcile-derived-access` also clears it. |
| Non-dry-run admin single-user reconcile requires `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED` | Low | Deliberate — the "materialisation authorised here" switch. Dry-run diagnostic is always available. |
| `get_settings()` LRU cache | Low | `compute_scope` reads `get_settings()` directly; flipping a flag needs a process restart (same as every other setting in this codebase). |
| BP grant fan-out (one manager → 55 employee rows in the synthetic data) | Low | By design (BP is employee-level). Real Reports-To spans are smaller; row volume is bounded by the directory. |

No frontend-only enforcement introduced. No client-wide automatic CM grant. No BP client expansion.

---

## 18. Corrected Azure Dev rollout plan

Each numbered step is a **separate approval**.

1. Review & approve the local commit (`feat/derived-access-bp-cm`, SHA in §16).
2. Back up Azure Dev SQL (snapshot / `bacpac`).
3. Rehearse `c1d2e3f4a5b6` + `c2d3e4f5a6b7` against a **copy** of Azure Dev SQL (`upgrade → downgrade → upgrade`); confirm one head.
4. Apply both additive migrations to Azure Dev SQL.
5. Deploy API + frontend with **all three flags `false`** (App Service settings: `DERIVED_ACCESS_READ_ENABLED=false`, `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED=false`, `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED=false`).
6. Regression check: `/api/v1/config` shows all three false; sign-in works; `/me`, staff, leave, calendar, admin unchanged.
7. Confirm no derived grants were created: `GET /admin/derived-access-grants` → `[]`; a scheduled sync's `step_results["derived_access"] == {"status": "disabled"}`.
8. Run **one explicitly authorised dry run**: `GET /api/v1/admin/derived-access/dry-run` (always available, zero writes). Review proposed created / revoked / ambiguous / binding-mismatch / malformed / unmatched counts with the owner.
9. Review the exact proposed grants (spot-check a known real Client Manager and a known real Reports-To manager).
10. Approve **one controlled materialisation**: set `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED=true`, run one LIVE sync (or `POST /admin/users/{id}/reconcile-derived-access?dry_run=false` per user), verify `derived_access` step `applied` with the expected counts.
11. Enable `DERIVED_ACCESS_READ_ENABLED=true` — `compute_scope` now honours grants.
12. Validate known BP and Client Manager accounts through `/me`, Assigned Team, Leave, photos, and View-As. Run cross-client / co-worker negative checks.
13. Enable `DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED=true` — per-login narrow reconcile.
14. Leave the scheduled full reconcile (`DERIVED_ACCESS_SYNC_RECONCILE_ENABLED`) on as the last step; monitor `derived_access.*` audit events and the orphans endpoint.
15. Monitor errors / audit / unauthorised-scope tests for a soak period.
16. UAT and Production remain unchanged.

---

## 19. Exact approvals still required

Separate sign-off for **each**:

1. Azure Dev **code deployment** (branch `feat/derived-access-bp-cm`).
2. Azure Dev **SQL migration** (`c1d2e3f4a5b6` + `c2d3e4f5a6b7`, additive, backup + copy-rehearsal first).
3. Azure Dev **dry run** (`GET /admin/derived-access/dry-run`).
4. **First materialisation run** (enable `DERIVED_ACCESS_SYNC_RECONCILE_ENABLED`, one controlled sync/reconcile).
5. Enable **`DERIVED_ACCESS_READ_ENABLED`** (scope starts honouring grants).
6. Enable **`DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED`** (per-login reconcile).
7. Keeping the **scheduled full reconcile** enabled ongoing.

UAT and Production are out of scope and need their own separate authorisations later.

_Stop here. No merge, push, deploy, Azure SQL change, flag enablement, or live sync without the corresponding approval above._
