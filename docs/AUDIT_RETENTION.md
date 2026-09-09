# Audit Retention Policy — Customer Portal V2

> **Status (2026-09, updated):** the retention **configuration** row (hot +
> cold windows per class + job state), the **indexes**, PII **minimisation**,
> the **read-only projection**, the **`audit_holds`** table, and the full
> **archive → verify → purge job** (application side, `LocalFileArchiveAdapter`)
> all ship. The job is **OFF by default** (`AUDIT_RETENTION_JOB_ENABLED=false`)
> and additionally requires `cold_enabled` on the config **and** a configured
> archive adapter (`AUDIT_ARCHIVE_LOCAL_DIR`) before it can delete anything; a
> **dry run** works regardless and touches nothing. A row is deleted only when
> it is (a) past hot+cold for its class, (b) written **and checksum-verified**
> into this run's archive, and (c) free of any active hold — verified by tests.
> **The only remaining piece is a real Azure Blob (cool + WORM) cold store — a
> cloud resource, blocked pending approval.**
>
> **Operator run:** `POST /api/v1/admin/audit-retention/run` with
> `{"dry_run": true}` (any `security_audit.view` holder) to preview;
> `{"dry_run": false}` (Portal Administrator, and only after enabling the two
> flags) for a live batch. Legal holds: `GET`/`POST`/`DELETE
> /api/v1/admin/audit-holds`. A daily scheduler tick (02:30 UTC) runs the same
> job when `AUDIT_RETENTION_JOB_ENABLED` is set; inert otherwise.

## 1. Scope

`audit_events` is the append-only security/administration action log
(`FLOW.md §6/§14`). It is never mutated after write. This document defines how
long each kind of row stays **hot** (searchable in the portal's Audit Log),
how it will later be moved to **cold** storage, and the conditions a future
purge must satisfy.

Scheduled BambooHR `sync_runs` rows are covered by the same operational window
(they surface in the Audit *timeline* as synthesised entries and are already
naturally bounded).

## 2. Retention classes

`app/services/audit_retention.py::retention_class(action)` maps every audit
action to exactly one class:

| Class | Actions | Hot window (default) | Cold (design) |
|---|---|---|---|
| **auth** | `auth.session_started` / `_ended` / `_login_failed`, `view_as.start` / `_end` / `_expired` | **365 days** | + 12 months, then purge |
| **admin** | role / permission grants & revokes, `user.portal_admin_*`, `user.activate` / `_deactivate`, `user.owner_protection_enforced`, client-relationship & team-assignment grants/revokes, pre-assignment lifecycle, derived-access grant & **config** changes, `employee.purge`, `data_explorer.view`, `audit_retention.config_updated` | **365 days** | + 6 years (or per legal), then purge |
| **operational** | `sync_run.trigger`, `derived_access.verify`, `derived_access_config.reconcile_all`, `derived_access.reconciliation_failed` | **180 days** | optional + 6 months |

Deny-by-default: an action not matched by an `auth.*` / `view_as.*` prefix and
not in the operational allow-list (`audit_classification.py`) is treated as
**admin** — the most conservative window — so a newly added action is never
under-retained by accident.

## 3. Configuration

`audit_retention_config` — one singleton row (`id = "singleton"`), created
lazily with the defaults above. Editable by a **Portal Administrator** only,
through `PUT /api/v1/admin/audit-retention-config`, audited as
`audit_retention.config_updated` (before/after values in `details`). Fields:

| Field | Meaning | Bounds |
|---|---|---|
| `auth_hot_days` / `admin_hot_days` / `operational_hot_days` | hot window per class | 30 – 3650 days |
| `cold_enabled` | the *future* archive job writes cold storage only when true | — |
| `archive_destination` | cold-storage target for the *future* job (e.g. a Blob container URL) | ≤ 256 chars |

`GET /api/v1/admin/audit-retention-config` (any `security_audit.view` holder)
reads it; `GET /api/v1/admin/audit-retention-projection` returns a **read-only**
count of rows already past each class's hot window — no row is touched.

## 4. Indexes (shipped)

Migration `a1b2c3d4e5f6` (Phase 1) added the composite indexes every audit
list and the keyset predicate need:

- `ix_audit_events_created_at_id (created_at, id)`
- `ix_audit_events_actor_user_id_created_at (actor_user_id, created_at)`
- `ix_audit_events_action_created_at (action, created_at)`
- `ix_sync_runs_started_at_id (started_at, id)`

These also make the retention projection and the future sweep cheap (an
index range scan per action, not a table scan).

## 5. PII minimisation (shipped)

`record_audit_event` runs `details` through `scrub_details()`
(`app/services/audit.py`): any value whose key contains `token`, `secret`,
`password`, `authorization`, `api_key`, `private_key`, `session_key`,
`bearer`, `date_of_birth` / `dob`, or `ssn` is replaced with `"[redacted]"`
before the row is written. Audit `details` must carry **aggregate counts and
identifiers**, never a token, a raw date of birth, or bulk PII.

## 6. Growth model

Fill from a Dev sample (`GET /admin/audit-retention-projection` +
`SELECT COUNT(*) FROM audit_events`):

```
rows/day ≈ admin_actions/day + sessions/day + sync_runs/day
```

Rough planning figure: ~200 admin actions/day + ~50 sessions/day + ~10 sync/day
≈ **~95k rows/year**; a row is ≈ 0.3–1 KB with the JSON `details` →
**~30–90 MB/year**. Azure SQL storage cost at that rate is negligible for a
12–24 month hot window; the driver for archival is **query performance and
policy**, not storage cost. Range-partitioning `audit_events` on `created_at`
is the lever if hot volume ever exceeds ~5M rows — not needed now.

## 7. Cold archive + purge — BUILT, DISABLED

The archive → verify → purge pipeline is **implemented**
(`app/services/audit_retention.py::run_retention_job`,
`app/services/audit_archive.py`) and wired to the scheduler
(`run_scheduled_retention`, daily 02:30 UTC), but stays **inert**: a physical
`audit_events` delete only happens when `AUDIT_RETENTION_JOB_ENABLED` **and**
the config's `cold_enabled` are both on **and** an archive adapter is
configured, and only after the archive step verifies (row count + sha256).
None of those are set in any environment.

1. **`run_retention_job(dry_run=True)`** — reports what *would* be archived /
   purged (`audit_retention.dry_run`); works regardless of the flags. Surfaced
   in the Management UI as the read-only archive-eligibility projection.
2. **`run_retention_job(dry_run=False)`** — archives rows past **both** the hot
   and cold window (and not under a legal hold) via the adapter, verifies, then
   physically deletes **only** the verified rows; audits
   `audit_retention.archived` + `.purged`; refuses the purge on a verify
   failure. **No manual ad-hoc purge endpoint exists.** Requires Portal
   Administrator + both flags.
3. **`audit_holds`** (migration `g1a2b3c4d5e6`) — `{scope_kind, scope_value,
   reason, placed_by, placed_at, released_at}`. While any active hold matches a
   row, that row is exempt from purge. Place / release are Portal-Administrator
   actions, exposed in the Management UI.

Adapters: `LocalFileArchiveAdapter` (NDJSON + sha256, Dev rehearsal only) and
`NullArchiveAdapter` (dry run). A real Azure Blob **cool + WORM** cold store is
the only remaining piece and is **blocked pending approval** of the storage
resource.

Azure SQL PITR (7–35 days) already covers the hot window for disaster
recovery; cold archive is for policy retention beyond that.

**Release 2.3.0:** the Management UI now exposes the retention policy, the
archive-eligibility projection, and legal-hold place/release, plus a 12-month
soft searchable-window default on the Audit Log (older records stay accessible
to an authorised administrator). Purge stays disabled; no audit records are
deleted.

## 8. Decisions still needing business sign-off

- The exact **cold** retention for the `admin`/security class (6 years assumed).
- Any regulator/contract minimum that overrides the table in §2.
- Whether **WORM immutability** is mandatory for the security class (affects
  the storage-account configuration, not this phase's code).
