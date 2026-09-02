# Derived Access Control Centre

Operational control for the derived **Business Partner** and **Client
Manager** capability. Replaces controlling the feature through hidden
Azure App Service settings with an **auditable, database-backed**
operational config and a **backend-enforced guided workflow**.

Two parts: the **engine** (config table, precedence resolver, workflow
state machine) and the **admin surface** (HTTP endpoints + the "Derived
Access Control Centre" panel under Admin → Access & Relationships).

---

## 1. The guided workflow

```
Preview  →  Reconcile all users  →  Review  →  Activate  →  Automatic maintenance
```

| Step | What it does | Persisted? |
|---|---|---|
| **Preview** | Dry-run reconciliation. Aggregates the grants/revocations that *would* happen, plus ambiguous / unmatched / malformed identities. | No — zero writes, always rolled back. |
| **Reconcile all users** | Materialises grants for real (create / verify / revoke, respecting suppressions and quarantines). Idempotent — safe to re-run. First success moves phase `NEW → RECONCILED`. | Yes — grants + `last_reconcile_*` metadata (counts only, never identity strings). |
| **Review** | A human step. No state of its own. | — |
| **Activate** | `compute_scope()` starts honouring reconciled grants. **Blocked until at least one successful Reconcile** (`phase != NEW`). | Yes — `phase = ACTIVE`. |
| **Automatic maintenance** | Reconcile automatically during BambooHR sync *and* at login. **Blocked until Active.** | Yes — `auto_maintenance_enabled = true`. |

Other actions:

| Action | Effect |
|---|---|
| **Pause** | Grants stop being used by authorization, without deleting them or touching any manual/admin-granted relationship. Also clears `auto_maintenance_enabled`. Reactivating (Activate again) restores the grants immediately — **no re-reconcile required** — but automatic maintenance must be re-enabled deliberately. |
| **Refresh this user's BambooHR access** | Per-user materialise / verify / revoke. Always available to a Portal Admin, decoupled from the workflow phase. A grant it writes only affects authorization once phase is `ACTIVE`. |
| **Emergency rollback** | Immediately `phase → PAUSED` and `auto_maintenance_enabled → false`. Never deletes grants or audit history. Safe (no-op) from any non-active phase. |

Every state change writes an audit event
(`derived_access_config.reconcile_all` / `.activate` / `.pause` /
`.auto_maintenance_enabled` / `.auto_maintenance_disabled` /
`.emergency_rollback`) with previous/next phase in `details`.

---

## 2. Phase state machine

```
        Reconcile all              Activate
 NEW ───────────────► RECONCILED ───────────► ACTIVE
                          ▲                   │  ▲
                          │      Pause /      │  │ Activate
                          │  Emergency rollback  │
                          └───────── PAUSED ◄────┘
```

`NEW` and `RECONCILED` both display as **"Reconciliation required"**;
`ACTIVE` → **"Active"**; `PAUSED` (or emergency override) → **"Paused"**;
an unrecognised phase → **"Error"**.

---

## 3. Configuration precedence

`resolve_effective_config()` (`app/services/derived_access_config.py`) is
the single resolver every gate reads through
(`compute_scope`/`_apply_derived_grants`, login reconcile in
`app/api/deps.py`, the BambooHR sync stage via `scheduler.py` /
`admin.py`). Strongest first:

1. **`DERIVED_ACCESS_EMERGENCY_DISABLE`** (env var / App Service setting).
   When set, derived access is fully OFF (read, sync-reconcile,
   login-reconcile) **regardless of the database row**. A database
   setting can never re-enable derived access while this is set. It also
   refuses the state-forward workflow transitions (Activate, Enable
   automatic maintenance) so nothing is armed to spring live the instant
   the override is cleared. Intended for a source-controlled-only
   rollback that does not depend on database access.
2. **The `derived_access_config` database row.** The normal day-to-day
   source of truth once the migration has run. Effective flags:
   `read_enabled = (phase == ACTIVE)`;
   `sync_reconcile_enabled = login_reconcile_enabled = (phase == ACTIVE AND auto_maintenance_enabled)`.
   Always internally consistent.
3. **Legacy `DERIVED_ACCESS_READ_ENABLED` / `_LOGIN_RECONCILE_ENABLED` /
   `_SYNC_RECONCILE_ENABLED`** deployment defaults. Used **only when no
   row exists yet** — a database that predates the migration, the deploy
   window before the migration runs, or a unit test that builds its own
   schema. The three flags stay independent here exactly as before this
   feature; the `phase` field in that fallback is a display-only
   projection and can look inconsistent for a mixed flag set (transient,
   resolved once the migration seeds a row).

If the `derived_access_config` table does not exist yet (new code live,
migration not yet run), the resolver logs a warning and degrades to tier
3 — it never 500s the request and never accidentally enables anything.

---

## 4. Migration `c4d6e8a0b2f3`

Creates the single-row table and **seeds the row from the environment's
current `DERIVED_ACCESS_*` flags at migration time**, so the upgrade
changes no observable behaviour:

- `READ_ENABLED` true → `phase = ACTIVE`,
  `auto_maintenance_enabled = (SYNC and LOGIN)`, `last_reconcile_at = now`.
- `READ_ENABLED` false → `phase = NEW`, `auto_maintenance_enabled = false`.

Fleet today: **Dev** = all three flags true → seeded `ACTIVE` + auto;
**UAT / Production** = all three false → seeded `NEW` (dormant).

The data step **refuses** (raises, before creating the table) if
`SYNC_RECONCILE_ENABLED != LOGIN_RECONCILE_ENABLED` — the new single
"automatic maintenance" bit cannot represent a mixed set, and silently
collapsing it would widen one of the two automatic paths.

Additive. Downgrade drops the table.

> **Downgrade is not state-preserving.** On a later re-upgrade the data
> step re-reads the *current* env flags. If derived access had been
> activated purely through the admin workflow (env flags still false, as
> in UAT/Prod), a downgrade + re-upgrade resets `phase` to `NEW` and
> derived access is OFF until an admin re-runs Reconcile + Activate.
> Treat a downgrade where the workflow has been used as an operational
> event that needs a follow-up reconcile + activate.

---

## 5. Rollout state

| Environment | Migration | Seeded phase | Effective derived access |
|---|---|---|---|
| Development | pending this change | `ACTIVE` + auto | unchanged (on, as today) |
| UAT | pending this change | `NEW` | unchanged (off / dormant) |
| Production | pending this change | `NEW` | unchanged (off / dormant) |

Turning UAT / Production on is now a Portal Admin action in the Control
Centre (Preview → Reconcile → Activate), not an App Service settings
edit.

---

## 6. Admin surface

### Endpoints (all `require_portal_admin`; the mutating ones also
`require_no_active_view_as`)

| Method + path | Action |
|---|---|
| `GET  /api/v1/admin/derived-access/status` | Plain-English status, technical detail, and the `can_*` availability hints. Read-only. |
| `POST /api/v1/admin/derived-access/preview` | Step 1 — dry-run. Returns the proposed changes; writes nothing (wrapped in a rolled-back SAVEPOINT). |
| `POST /api/v1/admin/derived-access/reconcile` | Step 2 — "Reconcile all users". Materialises grants; `NEW → RECONCILED` on first success. |
| `POST /api/v1/admin/derived-access/activate` | Step 4 — Activate. Body `{ "confirmation": "…" }`; in Production the value must equal `ACTIVATE DERIVED ACCESS IN PRODUCTION` or the call is `400`. Out-of-order (before a reconcile) is `403`. |
| `POST /api/v1/admin/derived-access/pause` | Pause. Keeps grants, clears automatic maintenance. |
| `POST /api/v1/admin/derived-access/auto-maintenance` | Step 5 — body `{ "enabled": bool }`. Enabling requires phase `ACTIVE` (`403` otherwise); disabling always allowed. |
| `POST /api/v1/admin/derived-access/emergency-rollback` | Break-glass — Pause + automatic maintenance off. Safe from any phase. |

A `DerivedAccessTransitionError` from the workflow layer becomes `403`.
The guided order and the Production phrase are enforced **server-side**;
the UI only greys buttons out using the `can_*` hints.

### UI

`Admin → Access & Relationships → Derived Access Control Centre`
(`DerivedAccessSection` in `apps/web/components/AdminView.tsx`):

- A status chip — **Active** / **Paused** / **Reconciliation required** /
  **Error** — plus phase, read state, automatic-maintenance state, the
  effective sync/login-reconcile flags, config source, environment, and
  the last-reconcile time.
- Buttons: *Preview changes*, *Reconcile all users*, *Activate derived
  access*, *Pause derived access*, *Enable / Turn off automatic
  maintenance*, *Emergency rollback* — each enabled only when its `can_*`
  hint is set.
- Activating in Production opens a prompt for the confirmation phrase;
  the entered text is sent to the endpoint, which re-checks it.
- An emergency-disable (`DERIVED_ACCESS_EMERGENCY_DISABLE`) banner shows
  when the env override is set, and Activate / automatic maintenance are
  blocked.
