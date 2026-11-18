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
