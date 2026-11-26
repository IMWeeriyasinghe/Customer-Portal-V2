# Core UI Pass — Data Issues Observed But Not Fixed

Per this pass's explicit scope: UI-only, no backend authorization or
schema changes. Anything below is rendered safely as-is; none of it is
"fixed" at the data/backend layer this pass.

## 1. Portal Admin's Assigned Staff view can include inactive/Terminated employees

`GET /api/v1/staff` does not filter by `Employee.status` (pre-existing,
already tracked in `docs/releases/DELIVERY_STATUS.md`'s known gaps). Non-admin
scope is already safe — the BambooHR sync only ever creates a `CURRENT`
`employee_client_assignment` for an active employee, so a non-admin's
visible set never includes an inactive person regardless. A Portal Admin
sees every employee unfiltered, so `dev-live.db`'s 158 inactive/Terminated
employees (out of 489) can appear in an admin's unfiltered "Assigned
Staff" list.

**Handled safely this pass, not fixed:** the rebuilt UI adds a visible
status badge (Active/Inactive) so an admin can see and distinguish this
at a glance rather than it being silently indistinguishable from an
active employee — this is the "strictly required to render the existing
valid API response safely" case the brief allows, not an authorization
change. No filtering logic was added or changed; the badge only labels
the `status` field the API already returns.

## 2. Employee photo — RESOLVED in the exact-parity pass (docs/qa/CORE_UI_PARITY.md)

Originally recorded here as "never populated." A deeper re-investigation
for the Assigned Team/Leave exact-parity pass found that **legacy does
show real photos** (sourced from BambooHR's `photoUrl` field via
`GET /employees`/`GET /employees/directory`) — the earlier "legacy never
had a photo asset" finding was wrong for this legacy build. Fixed: sync
now calls `client.get_directory()` (previously dead code) and populates
`Employee.photo_url`/`mobile_phone`; a new authenticated, scope-checked
`GET /api/v1/staff/{id}/photo` proxy serves it. Verified against a real
live sync: 489/489 employees got a real photo URL. See
`docs/qa/CORE_UI_PARITY.md` "Page 2 — Assigned Team" for the full writeup.

## 3. `manager_name`/`manager_email` sourced from a possibly-mislabeled Bamboo field

Recorded previously in `docs/integrations/bamboohr/BAMBOO_MAPPING.md` (Gate 3 session): the
legacy Client Details table's "manager name" field alias
(`customAustralianWorkingDaysandHours`) looks like a mismatched/odd field
name for what it's used for. Carried forward as informational display
data only (never used for authorization) — not touched this pass.

## 4. Leave balance `as_of_date` has whole-day granularity only

`upsert_leave_balance_snapshot` is idempotent by (employee, leave_type,
`as_of_date`), so a same-day re-sync updates the existing row - correct,
not a bug - but the UI's "as of {date}" display only ever shows whole-day
granularity, never a same-day intra-day update timestamp (`retrieved_at`
does carry that, but isn't surfaced in `LeaveBalanceOut`). Not changed
this pass since it would require a response-shape change.

**Related, and fixed in the exact-parity pass:** a sync run on a
*different* day creates a genuinely new snapshot row (correct - it's a
new historical data point), and both `GET /staff/{id}/leave-balances`
(the Assigned Team drawer) and the new team-wide endpoints now correctly
show only the latest snapshot per leave type, not every historical one.
Before this fix, running two live syncs on different days (as this pass
did, to populate real photo/phone data) made the drawer visibly show the
same leave type twice with two different "as of" dates - a real display
bug, not a data issue, now corrected in `app/repositories/leave_reads.py`.
