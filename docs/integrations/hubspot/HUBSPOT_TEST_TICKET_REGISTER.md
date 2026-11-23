# HubSpot test-ticket register — Customer Portal V2

Tracks every proposed and actually created HubSpot ticket in the controlled
integration-validation exercise. **Hard limit: 2 tickets in total**, across
DEV, UAT, Production, direct API calls, portal tests, retries and scripts.

The machine-readable companion is
[`hubspot_test_ticket_ledger.json`](hubspot_test_ticket_ledger.json). Every
create attempt is written there (status `INTENDED`) **before** the POST is
sent. A timeout or ambiguous response is marked `UNCERTAIN`, still counts
against the limit, and must be reconciled by a reference search before any
further create. The ledger is never reset.

No credentials, Authorization headers or real customer data are recorded here.
Test tickets use clearly labelled test content and an internal staff tester (never a customer
identity; see "Controlled live test" in MERCHANDISE_HUBSPOT_SETUP.md), the subject prefix
`[TEST - CUSTOMER PORTAL V2]` and the first line
`Integration validation only - not a real customer request.`

## Status summary

| Item | Value |
|---|---|
| Tickets created | **0** |
| Attempts counted against the limit | **0 of 2** |
| Exercise state | **Awaiting approval.** Dedicated Service Key verified read-only on 2026-11-20 (all reads PASS). Destination configured and verified READY on DEV (2026-11-23: pipeline `969201557` Branded Merchandise Requests, initial stage `1496796294` New, `portal_request_reference` unique single-line text). Still required before ticket 1: HubSpot admin's written confirmation of account-wide email safety (workflows, closed-ticket surveys, SLA/assignment notifications), a named eligible internal tester, and explicit approval of the one-ticket window (`HUBSPOT_LIVE_REQUESTERS` limited to that tester) |
| HubSpot portal (hub) ID | 24039514 (STANDARD, Australia/Brisbane, na1) |

## 2026-11-23 update

The HubSpot administrator created the **Branded Merchandise Requests** ticket pipeline (`969201557`) with stages
New `1496796294` (open), In Progress `1499071515`, Waiting on Client `1496796295`, Ordered `1496796296` (open) and
Completed `1496796297` (closed), and the ticket property `portal_request_reference` (single-line text, unique values,
writable). Read-only verification (GET only) returned READY. The DEV API now has `HUBSPOT_EXPECTED_PORTAL_ID`,
`HUBSPOT_TICKET_PIPELINE_ID` and `HUBSPOT_TICKET_STAGE_ID` set; `HUBSPOT_TRANSPORT` stays `null`. Ticket searches
(pipeline `969201557`, `MR-` subject, `portal_request_reference` present) all returned 0. No ticket was created;
the counter remains **0 of 2**.

## 2026-11-20 update

A dedicated Service Key (Customer Portal V2 - Merchandise Integration) replaced the shared token in the
DEV vault only. Read-only verification passed for tickets, pipelines, properties, contacts, companies and
owners (see MERCHANDISE_HUBSPOT_SETUP.md). No ticket was created; the counter remains **0 of 2**.

Later the same day, a pre-deployment re-check (GET requests and ticket searches only) found the pipelines unchanged,
`portal_request_reference` still absent (404), and no existing ticket with an `MR-` reference or "Merchandise" in
its subject. No ticket was created; the counter remains **0 of 2**.

After the v2.21.0 DEV deployment (2026-11-20, `d72c8c2`): the deployed setup check, run read-only against live HubSpot,
issued GET requests only; a ticket search again found no portal tickets. Ticket creation stays off
(`HUBSPOT_TRANSPORT=null`). No ticket was created; the counter remains **0 of 2**.

## Why no ticket was created (2026-11-19)

Read-only verification found that the HubSpot private-app token stored in
`kv-dt-next-portal-{dev,uat,prod}/hubspot-access-token` (copied from
`kv-dt-zapauto-prod`) is granted only `crm.objects.deals.read` and `oauth`.
HubSpot returned 403 for tickets (read and search), ticket pipelines, ticket
properties, companies, contacts and owners. A create would certainly fail,
and no destination pipeline/stage could be discovered or confirmed safe, so
the Phase E prerequisites are not met.

Expanding the scopes of that credential would change the other Production
integration's app and needs separate authorization.

## Proposed tickets (not created)

| Seq | Purpose | Environment | Pipeline / stage | Subject | State |
|---|---|---|---|---|---|
| 1 | Basic create + read-back of one synthetic request through the portal's own transport (`HubSpotTicketTransport`), verifying subject, pipeline/stage, client, requester, product, reference and reconciliation search | DEV (`azure-dev`), scoped test configuration only | TBD: isolated test pipeline to be confirmed | `[TEST - CUSTOMER PORTAL V2] Merchandise Request \| Synthetic Test Client Pty Ltd \| Branded Merchandise: … \| MR-…` | PROPOSED, blocked on scopes and destination |
| 2 | Reserved; only if ticket 1 cannot also prove the end-to-end portal path | DEV | as above | as above | RESERVED, prefer not to use |

Synthetic identities for the tests: client **Synthetic Test Client Pty Ltd**,
requester **Portal Integration Tester** (a dedicated DEV test user).

## Created tickets

None.

| Seq | HubSpot ticket ID | Portal reference | Created (UTC) | API operation | Outcome | Verified | Discard needed | Cleanup owner | Cleanup confirmed | Final disposition |
|---|---|---|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | — | — | — | — |
