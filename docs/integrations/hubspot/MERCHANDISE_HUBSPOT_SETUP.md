# Merchandise Requests → HubSpot tickets: setup and activation

**Status (v2.17.0):** the code is complete and tested against mocks.
- **Dev** runs with `HUBSPOT_TRANSPORT=null`. Requests are stored as `RECORDED_ONLY`, no HTTP call is made, and the UI says
  "Request recorded in DEV — HubSpot submission is disabled."
- **UAT/Prod are not configured.** Nothing on this page has been done yet; each step needs explicit approval.

## How it works
1. A Client User or Client Manager submits one item for a client they have an *active* relationship with. The submission
   always comes from the real signed-in person; it is refused during View-As.
2. The API stores a `merchandise_requests` row. Its `idempotency_key` is generated once per browser form and is
   **unique**, then the API calls `POST /crm/v3/objects/tickets`. The customer sees success only after HubSpot returns a
   ticket id.
3. Each outcome maps to a status:

   | HubSpot outcome | Status | What happens next |
   |---|---|---|
   | Connection refused, or HubSpot answers 4xx/429 | `FAILED` | No ticket exists. The customer can press "Try again" (same key). |
   | Timeout, 5xx, dropped connection, unreadable 2xx | `UNCERTAIN` | **Never retried automatically.** |

4. Resolving `UNCERTAIN`:
   - A customer "Check status", or an admin "Check HubSpot again", searches HubSpot for the portal reference
     (`MR-XXXXXXXX`).
   - Found → `SUBMITTED`.
   - Not found → stays `UNCERTAIN`. HubSpot search is eventually consistent, so a miss proves nothing.
   - An administrator then checks HubSpot directly and either **links** the ticket or **releases** the request for a
     retry. Both actions are audited.

## Branded Merchandise ticket content (v2.20.0)
For a Branded Merchandise request, the ticket text adds lines from the immutable product snapshot taken at submission:
product name, product type, product SKU, variant (for example "M / Navy"), size, colour, variant SKU, the measurements in cm,
quantity and special requirements.

If the customer attached branding artwork, the ticket names the file and points staff to Customer Portal V2 → Management →
Merchandise Requests (by `MR-` reference). It **never** contains a storage or SAS URL. Idempotency and reconciliation are
unchanged.

## Required from the HubSpot administrator / Imaz / IT (blocks UAT and Prod)

| # | Item | Notes |
|---|---|---|
| 1 | Private-app access token, **one per environment** | Scope `tickets` (create plus search). Stored only in Key Vault (`hubspot-access-token`) and referenced by the API setting `HUBSPOT_ACCESS_TOKEN`. Never in code, logs or tickets. |
| 2 | Ticket pipeline id | `HUBSPOT_TICKET_PIPELINE_ID` |
| 3 | Initial stage id | `HUBSPOT_TICKET_STAGE_ID` |
| 4 | Routing owner (optional) | `HUBSPOT_TICKET_OWNER_ID` (numeric owner id) |
| 5 | Custom ticket property `portal_request_reference` (single-line text) | Used for reliable reconciliation. If it can't be created, set `HUBSPOT_REQUEST_REFERENCE_PROPERTY=` (blank); search then falls back to the reference embedded in the subject. |
| 6 | **Isolated UAT destination** | A HubSpot test account, or a pipeline nobody works operationally, so UAT tickets never reach the real queue. |
| 7 | Confirmation that no company/contact association is needed for routing in V1 | V1 sends client and requester details in the ticket body only. |
| 8 | Who receives the first Prod verification ticket | For the go-live check. |

## Activation per environment (each step needs approval)

| Env | Settings | Gate |
|---|---|---|
| Dev | `HUBSPOT_TRANSPORT=null` (default) | Done. Dev refuses `hubspot` unless `HUBSPOT_ALLOW_IN_DEV=true`. |
| UAT | `HUBSPOT_TRANSPORT=hubspot` plus the token (Key Vault reference), pipeline, stage and reference property for the **UAT test destination** | Gate 6: internal requesters only, at least 3 test tickets including a forced-timeout case. |
| Prod | Same, with the approved production values. Deploy with `MERCHANDISE_REQUESTS_ENABLED=false`, then enable after approval. | Gate 7: one first-ticket verification, then 24 h monitoring. |

The API refuses to start with `HUBSPOT_TRANSPORT=hubspot` if the token, pipeline or stage is missing (fail-closed).

**Kill switches** (no deploy needed):
- `MERCHANDISE_REQUESTS_ENABLED=false` hides the service and returns 404 from its endpoints.
- `HUBSPOT_TRANSPORT=null` keeps requests coming in but stops ticket creation.
- `MERCHANDISE_DISABLED_ITEMS=gift_voucher,...` withdraws individual items.

## Credential verification (2026-11-19, read-only) — superseded

> Superseded on 2026-11-20 by the dedicated Service Key (next section). Kept for history: the
> shared Zapier-replacement token below is no longer used by Customer Portal DEV.

The shared private-app token (`hubspot-access-token`, now held in each portal
vault and referenced by `HUBSPOT_ACCESS_TOKEN`) belongs to HubSpot portal
**24039514** but is granted only `crm.objects.deals.read` and `oauth`.

| Capability | Required scope | Granted | Read-only evidence | Status |
|---|---|---|---|---|
| Token accepted / account identity | any | yes | token-info 200, account-info 200 | PASS |
| Create ticket | `tickets` | no | — (not attempted) | FAIL (missing scope) |
| Read / search tickets (reconciliation) | `tickets` | no | 403 | FAIL |
| List ticket pipelines and stages | `tickets` | no | 403 | FAIL |
| Read ticket properties (`portal_request_reference`) | `tickets` / `crm.schemas.tickets.read` | no | 403 | FAIL |
| Search / read companies | `crm.objects.companies.read` | no | 403 | FAIL |
| Search / read contacts | `crm.objects.contacts.read` | no | 403 | FAIL |
| List owners | `crm.objects.owners.read` | no | 403 | FAIL |
| Ticket associations (write) | `tickets` + companies/contacts write | no | label read 200 but empty | FAIL |

**Recommendation:** do not widen the shared token (it belongs to another
Production integration). Create a dedicated Customer Portal private app in
portal 24039514 with `tickets`, `crm.objects.companies.read`,
`crm.objects.contacts.read` and `crm.objects.owners.read`, store its token
under the same secret name in each portal vault, and repeat the read-only
probe before any test ticket. Track tests in
[HUBSPOT_TEST_TICKET_REGISTER.md](HUBSPOT_TEST_TICKET_REGISTER.md).

## Test-ticket marking (v2.20.1)

`HUBSPOT_TEST_TICKETS=true` prefixes every subject with
`[TEST - CUSTOMER PORTAL V2]` and starts the content with
`Integration validation only - not a real customer request.` The API refuses
to start with `HUBSPOT_TRANSPORT=hubspot` in any environment other than
`prod` unless this flag is set.

Ticket subject: `Merchandise Request | {Client} | {Item} | {Portal reference}`.
Content sections: REQUEST, CLIENT COMPANY, REQUESTER (name, email, portal
user ID of the authenticated submitter), MERCHANDISE, ARTWORK (filename and
in-portal location only), special requirements, source/reconciliation line.
Company/Contact association is not implemented: the token cannot read either
object, and V1 carries client and requester details in the ticket body.

## Dedicated Service Key verification (2026-11-20, read-only)

A dedicated HubSpot Service Key, **Customer Portal V2 - Merchandise Integration**, was created in
portal 24039514 and stored as a new version of `kv-dt-next-portal-dev/hubspot-access-token` (version
`b046f9eb…`; the previous version is kept enabled). UAT and Production vaults still hold the old
shared token and are unchanged. The App Service reference is versionless, so DEV picks the new version
up at its next Key Vault reference refresh (restart, settings change, explicit refresh, or the ~24 h
platform refresh).

Verified with GET/search calls only (no record created, updated or deleted); the key was read into
process memory only, never printed or written.

| Capability | Scope | Result |
|---|---|---|
| Token / account (portal 24039514, AUD, Australia/Brisbane) | — | PASS |
| Granted scopes | `crm.objects.tickets.read/write`, `crm.objects.companies.read`, `crm.objects.contacts.read`, `crm.objects.owners.read`, `crm.schemas.tickets.read` | PASS (exactly as requested) |
| List ticket pipelines and stages | tickets read | PASS |
| Read ticket properties | `crm.schemas.tickets.read` | PASS |
| Read / search tickets (reconciliation) | tickets read | PASS (0 existing `CUSTOMER PORTAL V2` tickets) |
| Read / search contacts by email | contacts read | PASS |
| Read / search companies | companies read | PASS |
| List owners | owners read | PASS (49 owners) |
| Ticket→Contact / Ticket→Company association types | — | PASS (types 16, 339; 26 = Primary) |
| Create ticket / create association | tickets write | NOT VERIFIED — requires the approved controlled test |
| Create the reference property | `crm.schemas.tickets.write` | NOT GRANTED (intentionally) — a HubSpot admin creates it |

### Ticket pipelines (for the destination decision)

| Pipeline (id) | Open stages (id) | Notes |
|---|---|---|
| Customer Support Requests Pipeline (`0`) | New/Open (`1`), Assigned Tickets (`2`), Waiting for Customer (`3`), Waiting on Back of House (`1458526034`) | Closed: Solved/Closed (`4`) |
| Customer Onboarding Pipeline (`737779344`) | Getting Started with Onboarding - Kick Off (`1073748060`), Team Member Setup (`1086782540`) | Closed: Onboarding Complete |
| Team Members Onboarding Pipeline (`794686321`) | Pre-Onboarding, Onboarding, Post-Onboarding | Closed: Complete |
| Back of House Internal Requests (`920131362`) | New (`1403890481`), Assigned (`1403890483`), Waiting (`1403743870`) | HubSpot marks **In Progress** as a closed state and **Completed/Closed** as open — looks misconfigured; confirm with the HubSpot admin before using it |

There is no dedicated Merchandise pipeline and no isolated test pipeline. **The destination
(pipeline, initial stage, optional owner) is a business decision and is not configured.**

### Reference property — required before enabling ticket creation

`HUBSPOT_REQUEST_REFERENCE_PROPERTY` defaults to `portal_request_reference`, which **does not exist** in
the portal; HubSpot would reject every ticket create (HTTP 400). Either:

1. **Recommended:** a HubSpot admin creates a ticket property — internal name
   `portal_request_reference`, label "Portal Request Reference", single-line text, **"Require unique
   values" on**. HubSpot then rejects a second ticket with the same reference (a server-side duplicate
   guard on top of the portal's idempotency), and reconciliation searches it exactly; or
2. set `HUBSPOT_REQUEST_REFERENCE_PROPERTY=` (empty): the reference stays in the subject and body and
   reconciliation searches the subject instead (less precise).

### Contact / Company association (v2.21.0)

After a ticket id is recorded (and after reconciliation finds one), the portal links the ticket to:

- the HubSpot **Contact** whose email equals the actual requester's verified email — only when exactly
  one Contact matches;
- that Contact's **Company** — only when the Contact has exactly one associated Company.

The portal client name is never used to guess a Company; Contacts and Companies are never created; a
missing, ambiguous or failed link never changes the request status or causes a retry. Each outcome
(`linked`, `no_match`, `ambiguous`, `no_contact`, `failed`, `skipped`) is in the audit event
`merchandise_request.hubspot_linked` so staff can add the link in HubSpot. Disable with
`HUBSPOT_LINK_RECORDS=false`.

### Setup check (v2.21.0)

Management → Merchandise Requests → **Check HubSpot setup** (`GET
/api/v1/admin/merchandise-requests/hubspot-check`, `merchandise_requests.view`) verifies, with the
environment's own credential and GET requests only: credential/portal (set
`HUBSPOT_EXPECTED_PORTAL_ID=24039514` to pin it), pipeline, stage (must belong to the pipeline and be
open), owner and reference property. Works while `HUBSPOT_TRANSPORT=null` — run it in each environment
before enabling ticket creation, and as the post-deploy smoke check.
