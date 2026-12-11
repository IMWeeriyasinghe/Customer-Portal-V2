# BambooHR time-off approval provenance (v2.29.0)

What the official BambooHR API tells us about **who decided** a time-off request, and what the Customer Portal
does with it. Researched 2026-12-11 from the official reference (the older slugs such as
`time-off-get-time-off-requests-1` now return 404; the reference index lists the current ones).

## Sources

| Endpoint | Page |
|---|---|
| `GET /api/v1/time_off/requests` (legacy list, used by the sync and the live read) | https://documentation.bamboohr.com/reference/list-time-off-requests.md |
| `GET /api/v1/time-off/requests/{id}` (newer single read) | https://documentation.bamboohr.com/reference/get-time-off-request.md |
| `GET /api/v1/time-off/requests/{id}/comments` | https://documentation.bamboohr.com/reference/list-time-off-request-comments.md |
| `PUT /api/v1/time_off/requests/{id}/status` (deprecated) | https://documentation.bamboohr.com/reference/update-time-off-request-status.md |
| `POST /api/v1/time-off/requests/{id}/approvals` / `denials` (used by write-back) | https://documentation.bamboohr.com/reference/create-time-off-request-approval.md |
| `GET /api/v1/meta/users` | https://documentation.bamboohr.com/reference/list-users.md |
| Reference index | https://documentation.bamboohr.com/reference |

## Findings

1. **Decision-maker identity.** The list response has `status.status`, `status.lastChanged` (date only) and
   `status.lastChangedByUserId`, documented as "the user ID who last changed the status". It is a BambooHR
   **user** id, not an employee id. It is the *last modifier* of the status, not a documented approver. The newer
   single read has the same idea as `statusUpdatedAt` / `statusUpdatedBy`.
2. **No approver name or email** exists in any time-off response.
3. **No approval history.** No documented endpoint returns a request's status history or distinguishes who
   approved from who edited. The "Time Off history" resource is the *balance* ledger, not approval history.
   Comments are free text with an author employee id; nothing says they are written on approval.
4. **Approval vs edit.** Not distinguishable from documented fields. `updated` moves on approval, denial,
   cancellation, supersession or edit. Editing a pending request supersedes it with a **new id**.
5. **Manager note.** `notes.manager` is returned (omitted with `excludeNote`). The portal already uses its own
   unique reference (`Ref CP-…`) in this note as positive evidence of a portal decision (v2.28.0).
6. **`GET /meta/users`** is read-only and returns an object keyed by user id: `id`, `employeeId` (0 if none),
   `firstName`, `lastName`, `email`, `status` (`enabled`/`disabled`), `lastLogin`. Scopes `user` /
   `user:management`. The doc does not state explicitly that these ids are the same as `lastChangedByUserId`, though
   both are documented as BambooHR user ids.

## What the portal does

| Origin | When | Approver shown |
|---|---|---|
| `customer_portal` ("Customer Portal") | A ledger row with `actor_attribution = portal` (definitive 2xx to our own POST, or our reference in the manager note) whose decision matches the current status. | The immutable snapshot taken **before** the BambooHR call: name, email, user id, authority, client context, note. |
| `bamboohr` ("BambooHR") | ALL of: no verified portal row explains the status; `BAMBOO_USER_DIRECTORY_ENABLED=true`; `BAMBOO_INTEGRATION_USER_ID` configured; `lastChangedByUserId` is not that id; and it resolves in `/meta/users` to a named user. | "Last status change in BambooHR by" the resolved user - **internal/admin viewers only**. Customers see the origin, not the person. |
| `unverified` ("Approval source unverified") | Everything else: historical requests, directory off, id missing/unknown, change made by the integration user, portal attempt that could not be attributed. | "Approver information unavailable". |

- Pending and cancelled requests have no origin and no approver.
- `lastChangedByUserId` is stored as `integration_actor` (technical identity) and is **never** presented as the
  human approver on its own.
- A later sync never overwrites a verified portal origin: the sync does not record an observation for a status that a
  verified portal row explains (unless BambooHR's `updated` moved more than 10 minutes after the portal decision).
- **Users directory call:** only when `BAMBOO_USER_DIRECTORY_ENABLED=true` (default **false**). One read-only
  `GET /meta/users` per `BAMBOO_USER_DIRECTORY_TTL_MINUTES` (default 360), in-process cache, made only by the
  post-sync leave approval step. A failure leaves decisions `unverified`; it never fails the sync. The API key may
  lack the `user` scope - verify in DEV before enabling anywhere.

### Limitations (stated in Help and UI)

- Even "BambooHR" origin means *the last person to change the status in BambooHR*, which BambooHR does not document
  as the approver. It is the best available evidence, not proof.
- An edit after a decision can change `lastChangedByUserId`; the portal cannot tell.
- Multi-step BambooHR approval chains are not exposed; only the last change is visible.

## Audit

- Portal decisions: every ledger state change is audited with origin, actor name/email/authority, employee, client,
  BambooHR request id, decided_at, confirmation status, outcome, correlation id.
- Externally observed decisions: `leave_approval.external_decision_observed`, one per
  `(request id, status, BambooHR updated)` dedupe key (UNIQUE in `leave_external_decisions`). Repeated syncs add
  nothing; a re-decision adds a new row and event; earlier events are never changed. The audit row needs an actor
  (`AuditEvent.actor_user_id` is mandatory): the sync's own actor is used and `details.observed_by =
  "bamboohr_sync"`; a sync with no actor records the observation and the next sync with one audits it once.
- Admin audit views keep applying Back of House redaction: details carry `employee_id`, so names/emails are replaced
  for callers who may not see that employee.
