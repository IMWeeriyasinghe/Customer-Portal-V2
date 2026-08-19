# Core UI Pass — Data Issues Observed But Not Fixed

Per this pass's explicit scope: UI-only, no backend authorization or
schema changes. Anything below is rendered safely as-is; none of it is
"fixed" at the data/backend layer this pass.

## 1. Portal Admin's Assigned Staff view can include inactive/Terminated employees

`GET /api/v1/staff` does not filter by `Employee.status` (pre-existing,
already tracked in `docs/DELIVERY_STATUS.md`'s known gaps). Non-admin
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

## 2. Employee photo is never populated

`Employee.photo_url` exists in the schema and API response but is never
populated by the current BambooHR sync (no photo field is mapped in
`app/integrations/bamboo/source.py`). Legacy never had a photo asset
either (its avatar fallback is text-initials-only, no image file) — so
this is not a regression, but it means V2's `<Avatar>` component will
**always** render initials in practice against real data, never a photo,
even though the code path for a photo exists. Documented here so a future
photo-mapping pass isn't surprised to find zero real photo URLs to test
against.

## 3. `manager_name`/`manager_email` sourced from a possibly-mislabeled Bamboo field

Recorded previously in `docs/BAMBOO_MAPPING.md` (Gate 3 session): the
legacy Client Details table's "manager name" field alias
(`customAustralianWorkingDaysandHours`) looks like a mismatched/odd field
name for what it's used for. Carried forward as informational display
data only (never used for authorization) — not touched this pass.

## 4. Leave balance `as_of_date` can be identical across snapshots taken on the same calendar day

`upsert_leave_balance_snapshot` is idempotent by (employee, leave_type,
`as_of_date`), so re-running a sync on the same day updates the existing
row rather than creating a new one — this is correct idempotent behavior,
not a bug, but it means the UI's "as of {date}" display always shows a
whole-day granularity, never a same-day intra-day update timestamp
(`retrieved_at` does carry that, but it's not currently surfaced in the
API response's `LeaveBalanceOut` schema). Not changed this pass since it
would require a schema/response-shape change; the rebuilt Leave UI simply
displays the date it's given.
