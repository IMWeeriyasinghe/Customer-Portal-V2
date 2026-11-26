# Management Release 2.3.0 — Build Progress

Worktree: `C:/Projects/cpv2-2.3.0` · branch `feat/mgmt-2.3.0` · from `origin/develop @ 9e8c73e` · Alembic head at start `g1a2b3c4d5e6`.
Delivery: all phases built continuously; phased commits + full test suite are the internal gates; **one combined Dev deployment** at the end once every §24 DoD item is met. UAT/Prod untouched.

## Baselines (this Windows box, before any change)

- **Backend `pytest`**: 1012 passed · 7 failed · 8 errored — all pre-existing environmental:
  `test_live_bamboo_sync_cli_safety` (1F + 8E, subprocess/alembic on Windows),
  `test_migration_employee_number` (3F, migration subprocess),
  `test_migration_audit_retention_config::test_full_chain_single_head_ends_here` (1F — stale hard-pinned head; **fixed in this branch**),
  `test_scheduler::test_scheduled_sync_retries_transient_db_error_then_continues` + `::…after_a_failed_tick…` (2F — scheduler hits a real DB under load).
  Gate = no NEW failures beyond this set.
- **`ruff check .`**: 43× E501 + 3× RUF100 pre-existing in test files/scripts not touched here (present on `origin/develop`). All files changed in this branch are ruff-clean.
- **Frontend `vitest`**: full-parallel worker-startup timeouts on this box (documented flake). Gate runs use `--no-file-parallelism` / targeted files.

## Phase status

| Ph | Title | Code | Tests | Committed |
|----|-------|------|-------|-----------|
| 0 | Baseline & traceability | ✅ (plan §3, this file) | n/a | — |
| 1 | Backend latency | ✅ | ✅ 6F/1032P/8E (baseline) | `79650c8` |
| 2 | Inline-mutation architecture | ✅ core | ✅ FE 287; BE relationship/role green | `34ab70b` |
| 3 | Decomposition | ✅ (`e6ff310`, `5d2ff40`, Phase 3c) — 16 `components/admin/*` modules; AdminView 4488→1148. Users + Sync sections extracted (`UsersSection.tsx`, `SyncSection.tsx`); `users`/`setUsers` stay in the orchestrator (shared by Relationships/Team/pickers/last-admin guard) and pass down as a prop bundle. | FE 287 / AdminView 91 | committed |
| 4 | Table standard + URL state | ✅ | `useServerTable` (`5dad6d0`, +6 tests). BE: `list_users` sort/filter + `access_basis` chips & `access_basis[]` filter (`ff7ca3b`); relationships/preassignments/announcements sort+filter + `AnnouncementAdminOut.updated_at` (`50674cf`); NEW `GET /admin/manager-employee-assignments` roster (`83994f6`); data-explorer allowlisted column sort (`f2d4cc4`); audit-timeline column sort + keyset cursor (`5bf734c`); index migration `h2b3c4d5e6f7` (`58f348c`). FE wiring: Users + Access-basis + Data Explorer (`b4fbe54`, +5 UsersSection tests); Relationships / Preassignments / Dashboard-Content (`ef14e1e`); Team roster + Audit Log server sort (`cf10a00`). Sync History already keyset (untouched). | +30 BE / authz 453; FE 297 (1 pre-existing DashboardView flake) | committed |
| 5 | Overview uplift | ✅ (`d7029e0` core + `8b48b00` invitations widget + 5 tab badges from overviewSummary) | ✅ FE 306, BE overview/persona green | committed |
| 5b | Effective Access redesign | ✅ (`b5c13bf`) — grouped-by-area cards, plain-English names + raw key, source (Inherited via / Direct / Protected), granted-by/when/why, inline reason field + pre-change preview (no window.prompt/confirm), "Showing N of M". Authz behaviour preserved (API-enforced). | EffectiveAccessPanel 6, AdminView 91 | committed |
| 6 | Session/sign-in audit correction | ✅ | ✅ BE 1035 pass, FE 287 | `53f35b9` |
| — | VERSION 2.2.0 → 2.3.0 + RELEASE_MANIFEST | ✅ | check_version OK | `c61b7be` |
| 7 | Portal Invitations | ✅ (`9c8fc64` perm+migration, `21535d3` models+migration, `7391112` MailTransport, `1c791b5` endpoints+hook, `1fcb935` FE tab, `8b48b00` Overview). Null/no-send transport is the Dev default; the live `graph` send + Entra directory sync + B2B invite stay **operator/IT prerequisites** (shared mailbox + Graph Mail.Send/User.Invite.All app permissions + admin consent) — the complete feature is testable through the null transport. | BE +17 (mail/invitations/migrations), authz 463; FE +5 InvitationsSection | committed |
| 8 | Retention admin UI + Audit searchable window + doc fix | ✅ | ✅ FE 287 | `b9c501d` |

## Consolidated gate at HEAD `b9c501d` (branch `feat/mgmt-2.3.0`, 6 commits ahead of `origin/develop`)

- **Backend `pytest`**: 6 failed / **1042 passed** / 8 errored. The 6+8 are the
  exact pre-existing Windows-box environmental baseline (`test_live_bamboo_sync_cli_safety`,
  `test_migration_employee_number`×3, `test_scheduler`×2). **No new failures**; +30 passing vs pristine develop.
- **Frontend**: **287 passed / 24 files**; `tsc` clean; `eslint` clean.
- **Alembic**: single head `h1a2b3c4d5e6` (off `g1a2b3c4d5e6`, additive).
- **Ruff**: clean on every changed `apps/api/app` file.
- **NOT deployed** — Phases 3, 4-remainder, 5b, 7 are not done, so the user's
  "deploy only when every DoD item is satisfied" condition is not met.
| 6 | Session/sign-in audit correction | — | — | — |
| 7 | Portal Invitations | — | — | — |
| 8 | Consolidation + retention UI + version bump | — | — | — |

## Phase 1 — Backend latency — change log

New/changed files (all additive, reversible):

- **`app/core/request_cache.py`** (new) — `cached(db, key, factory)` / `invalidate(db, *prefixes)`; Session-scoped memo on `Session.info`.
- **`app/services/permissions.py`** — `compute_permissions` split into a `cached(...)`-wrapped shell + `_compute_permissions_uncached`; keyed `("perms", user.id, entitlements_enabled)`. Mapper-event listeners on `UserRole` / `UserPermissionGrant` / `User` (`after_insert|update|delete`) bust the `perms` memo — covers direct ORM mutations that skip the repo helpers.
- **`app/repositories/rbac.py`** — `grant_role` / `revoke_role` / `grant_permission` / `revoke_permission` also call `invalidate(db, "perms")` (belt-and-braces, fires before flush).
- **`app/services/derived_access_config.py`** — `resolve_effective_config` split into a `cached(("eff_derived_cfg",))` shell + `_resolve_effective_config_uncached`; `after_insert|update` listener on `DerivedAccessConfig` busts it.
- **`app/api/deps.py`** — `_track_session` now process-locally throttled (`session_track_request_throttle_seconds`, default 600; `_SESSION_TRACK_SEEN` dict keyed `(user.id, sid|fingerprint)`, self-pruning at 20k). The per-request `close_idle_sessions_for_user` call is **removed** (moved to the scheduler).
- **`app/services/user_sessions.py`** — new `close_all_idle_sessions(db)` (global form; scheduler runs it).
- **`app/services/scheduler.py`** — new `run_idle_session_sweep()` + `IDLE_SESSION_JOB_ID`; registered on a `*/30` cron **only when the scheduler is already running for sync/retention AND `session_idle_sweep_enabled` is true**. Test/local behaviour unchanged (flag defaults False).
- **`app/api/v1/admin.py`**
  - `grant_user_role` / `revoke_user_role` — `active_role_keys_for_user` calls collapsed 3→≤2; reuse `after_roles` for the response.
  - **new `PUT /admin/users/{user_id}/roles`** (`set_user_roles`) — bulk "set roles to exactly this set", one txn, one audit event per delta, the `portal_administrator`-removal guards apply. Replaces the role editor's N sequential POST/DELETE + portal-admin PATCH.
  - `patch_user_portal_admin` — `invalidate(db, "perms")` after the boolean flip.
  - `GET /admin/overview-summary` — `?fresh` param + a process-local TTL cache (`overview_summary_cache_seconds`, default 15), keyed `(engine id, sorted perms, view-as id)`.
- **`app/core/config.py`** — new settings: `session_track_request_throttle_seconds=600`, `session_idle_sweep_enabled=False`, `overview_summary_cache_seconds=15`.
- **`tests/test_migration_audit_retention_config.py`** — `test_full_chain_single_head_ends_here` → `test_full_chain_is_a_single_linear_head` (revision-agnostic; guards linearity, not a pinned final revision).

New tests: `tests/test_request_cache.py`, `tests/test_session_track_throttle.py`,
`tests/authorization/test_set_user_roles_bulk.py`, +1 case in `tests/authorization/test_overview_summary.py`.
`tests/authorization/conftest.py` — `client_factory` teardown clears `_OVERVIEW_SUMMARY_CACHE`.

### Deploy-time config for Phase 1 (Dev app settings, applied at the single combined deploy)
- `SESSION_IDLE_SWEEP_ENABLED=true` (enables the 30-min global idle sweep; the per-request sweep is gone).
- Others default fine; `OVERVIEW_SUMMARY_CACHE_SECONDS` / `SESSION_TRACK_REQUEST_THROTTLE_SECONDS` can stay default.

## Phase 2 — Inline-mutation architecture — change log

- **`apps/web/lib/useResource.ts`** (new) — module-level per-key cache; shared in-flight promise; `mutateResource` (sync splice, no network); `invalidateResource` (one shared background refetch for live subscribers); 5-min TTL. + `__tests__/useResource.test.tsx`.
- **`apps/web/lib/useMutation.ts`** (new) — per-row mutation state: synchronous `pendingId`, double-submit guard (in-flight `Set`), inline `error={id,message}` + `succeededId`, `run(id, fn, {onSuccess,onError})`. Pessimistic (nothing applied until the server responds) but the pending indicator is instant; indeterminate — no percentage. + `__tests__/useMutation.test.ts`.
- **`apps/web/lib/MeContext.tsx`** — `refetchMe()` added (bumps an internal tick in the effect dep array). Called after a role mutation on the current user.
- **`apps/web/lib/api.ts`** — `setUserRoles(auth, id, roleKeys[])` (PUT bulk); `getOverviewSummary(auth, fresh?)` (`?fresh=1`).
- **`apps/api/app/api/v1/admin.py`** — `create_user_client_assignment` / `patch_user_client_assignment` now return the full `RelationshipOut` (via new `_relationship_out` helper: `+user_email`, `+client_name`, `+revoked_at`) so the console splices the row without a refetch. `UserClientAssignmentOut` import dropped (unused).
- **`apps/web/components/AdminView.tsx`**
  - Overview effect: `refreshing` removed from deps; new debounced `bumpOverview()` (400 ms) is the only mutation-driven Overview refetch, and it passes `?fresh=1`.
  - `runAction(action, keys?, { apply?, bumpOverview? })` — `apply` splices the returned entity (no dataset refetch); legacy `refresh({keys})` path kept for un-migrated sites.
  - **Migrated to splice + inline feedback**: function-role editor (now one `api.setUserRoles` bulk call + `is_portal_admin` boolean sync, splices the row + `bumpOverview` + `refetchMe` if self; atomic failure re-syncs from `getAdminUserDetail`); user activate/deactivate (`userMut` per-row spinner "Deactivating…/Activating…" + inline error + Retry, splices the row); relationship grant/revoke (splice `relationships`); announcement toggle-active (splice).
  - **Scoped (no longer full fan-out)**: preassignment create + reject, announcement create/update + delete — now pass `MUTATION_KEYS.*` + `bumpOverview`.
- **`apps/web/__tests__/AdminView.test.tsx`** — role-editor test group rewritten to the bulk `setUserRoles` contract (6 tests): single bulk call, splice-not-refetch, atomic-failure re-sync, portal_administrator boolean sync. `setUserRoles` added to the api mock + a `beforeEach` default.

## Phase 5 (core) — Overview uplift — change log

- **`components/admin/OverviewSection.tsx`**
  - `KpiCard` — the 5 KPI cards now use a gradient-background outer button + a
    solid inner box (`rounded-[calc(0.5rem-3px)]`), fixing the square-corner bug
    (`border-image` suppressed `border-radius`). `.dt-card` hover-lift, pointer
    cursor, real `<button>`.
  - `StackedBar` — hand-rolled inline-SVG horizontal stacked bar (no chart dep),
    cumulative offsets computed with `reduce` (no render-time mutation).
  - `Dot` "warn" tone → `--dt-brand-orange-happy` token (was a bare `#f59e0b`).
  - `contentSummary` widget redesigned: active / scheduled / expiring-soon /
    expired / inactive `StackedBar` + hero·news line + a "N need attention →"
    deep-link. (was just "N hero · M news").
  - `OverviewGo` type: `go(cat, target?: Record<string,string>)`. KPI/`content`
    deep-links now carry `{sub, status, has_direct_grant}` intent.
- **`components/AdminView.tsx`**
  - `visibleCategories(me)` — Overview shown to **any** caller with ≥1 Management
    permission (was: only a holder of *every* area). Safe: the summary endpoint
    and the widget registry both filter per-permission.
  - `CATEGORY_PERMISSIONS.access` widened with `derived_access.view/.manage` so a
    Portal Operations Manager can reach the Derived Access sub-section.
  - `goToCategory(cat, target?)` — sets the tab and reflects `target` into the
    URL query string (`?tab=…&sub=…&status=…`) via `history.replaceState`
    (shareable / reload-safe; sections consume the params in Phase 4).
- **`apps/api/app/api/v1/admin.py` `_overview_content`** + **`OverviewContentOut`**
  — new fields `active / scheduled / expiring_soon / expired / inactive /
  needs_attention` (image-without-alt + expired-still-active). `false()` import
  added. `apps/web/lib/api.ts` `OverviewContent` type extended.
- **`__tests__/AdminView.test.tsx`** — the 4 persona/nav tests updated: delegated
  personas now get an Overview tab; Ops Manager lands on Overview (Sync tab
  clicked explicitly for the keyset-paged history assertion).
- Fixed one pre-existing E501 in `schemas/admin.py` (touched file).

## Phase 6 — Session/sign-in audit correction — change log

**Migration `h1a2b3c4d5e6`** (off `g1a2b3c4d5e6`, additive) — `user_sessions` +=
`auth_event VARCHAR(16) NOT NULL DEFAULT ''`, `last_auth_at DATETIMEOFFSET NULL`,
`renewal_count INT NOT NULL DEFAULT 0`; index `ix_user_sessions_user_id_ended_at`.
mssql-safe downgrade. + `tests/test_migration_user_session_auth_event.py`. **New head: `h1a2b3c4d5e6`.**

- **`services/user_sessions.py`** — `establish_or_touch_session` rewritten:
  - Trust model: a real `sid` + `auth_time` claim are authoritative. The SPA's
    `X-Auth-Event` header is a **hint only** — it never makes an event
    `interactive` without a trusted `auth_time`.
  - `auth_time` is the discriminator: a trusted **newer** `auth_time` for the
    same session key → close the old row (`superseded` + `auth.session_ended`),
    open a new one + `auth.session_started` with `event="reauth"`. Same/older →
    a throttled touch; a `renew` hint bumps `renewal_count`, no audit.
  - New-session event terminology: `interactive` (claim-backed), `portal_session`
    (hint-only establishment — technically accurate, not a confirmed sign-in),
    `dev`. `SESSION_FINGERPRINT_WINDOW` 12 h → **4 h**.
  - `close_all_idle_sessions` now writes `auth.session_ended` (reason `idle`) per row.
  - `end_session` with **no** `session_id` now closes only the user's **newest**
    open row (was: every open row).
- **`api/deps.py`** — `_track_session` reads `X-Auth-Event`/`X-Auth-Time` (hints)
  and the `auth_time` **claim** (trusted); passes both to
  `establish_or_touch_session`; stashes `request.state.app_session_id`; the
  throttle bypasses for an `interactive` hint / new `auth_time` so a genuine
  sign-in is always recorded.
- **`api/v1/me.py` + `schemas/me.py`** — `MeOut.app_session_id` (from
  `request.state`). `read_me` takes `request: Request`.
- **`services/audit_categories.py`** — new 4th category `sessions`;
  `auth.session_*` / `auth.login_failed` / `view_as.*` remapped to it.
- **SPA**: `lib/msal.ts` `getSessionHints()` (+ `clearInteractiveAuthHint()`) —
  `authEvent` = "interactive" for the first call after a fresh redirect account,
  "renew" otherwise; `authTime`/`sid` from `account.idTokenClaims`.
  `lib/useAuth.ts` — real-token `headers` carry `X-Auth-Event`/`X-Auth-Time`/
  `X-Id-Sid` + `X-App-Session`; `signOut()` passes the app-session id (closes
  exactly that row). `setStoredAppSessionId` in `sessionStorage`. `MeContext`
  stores `me.app_session_id` + clears the interactive hint after the first `/me`.
  `Me` type + `getOverviewSummary` unaffected.
- Tests: `tests/test_user_session_auth_event.py` (+7) — reauth on newer
  auth_time, touch on same, renew-count bump, portal_session vs interactive,
  idle-sweep audit, end_session newest-only. `useAuth.test.tsx` updated for the
  hint header. **Remaining (this phase): the Audit Log UI "Sessions & sign-in" tab.**

## Phase 8 — Retention admin UI + Audit searchable window — change log

- **`components/admin/RetentionPanel.tsx`** (new) — collapsible panel in the
  Audit Log section (`security_audit.view` to view, Portal Administrator to
  edit): hot-days per class (auth / admin / operational, editable 30–3650), the
  read-only archive-eligibility **projection** (`plan_retention_sweep`), and
  legal-hold **place / release** (`audit_holds`). **No purge control.**
- **`lib/api.ts`** — `runAuditRetentionDryRun`, `listAuditHolds`,
  `createAuditHold`, `releaseAuditHold` + `AuditRetentionProjection` / `AuditHold`
  types (the three config stubs were already present, now consumed).
- **`AdminView.tsx` `AuditHistorySection`** — the `since` filter defaults to
  **12 months ago** (soft searchable-window) with a one-line banner explaining
  it and how to widen it; clearing "From" searches the full retained history.
- **`docs/operations/AUDIT_RETENTION.md` §7** rewritten from "DESIGN (not built)" to
  "BUILT, DISABLED" to match the shipped code; adds the 2.3.0 UI status.

## Remaining phases (NOT started / partial)

| Ph | Status | Notes |
|----|--------|-------|
| 4 (table standard) | not started | `useServerTable` hook + server-side pagination/search/filter/column-sort for Users (+ `access_basis` column), Relationships, Team Assignments (new list endpoint), Preassignments, Dashboard Content, Audit Log (keyset + column sort), Data Explorer (allowlist sort); `h5…` index migration. Sync History already keyset. |
| 5b (Effective Access redesign) | not started | the "too basic" panel; backend `EffectiveAccessOut` already has everything needed |
| 7 (Portal Invitations) | not started | new tab + permission + `portal_invitations` / `entra_directory` models + migrations + MailTransport (Null default) + candidate endpoint + status model + Overview widgets. Live `graph` send needs the IT prerequisites (shared mailbox + Graph Mail.Send app permission + admin consent). |

### Deferred within Phase 1 (deliberate, not scope reduction)
- Audit `commit=True`→`commit=False` on the relationship/team/preassignment paths: the repo helpers (`grant_client_assignment`, `add_team_member`, `create_preassignment`, …) all commit internally, so converting needs 6 repo fns + their callers + tests changed for a ~1-transaction/mutation saving that is dominated by the Phase 2 fan-out removal. Revisit only if perf numbers require it.
