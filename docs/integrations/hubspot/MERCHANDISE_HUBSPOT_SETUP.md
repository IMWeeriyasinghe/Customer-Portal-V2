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
| 1 | Service Key / private-app token, **one per environment** | Scopes `crm.objects.tickets.read`/`.write`, `crm.objects.contacts.read`, `crm.objects.companies.read`, `crm.objects.owners.read`, `crm.schemas.tickets.read` (DEV: done 2026-11-20). Stored only in Key Vault (`hubspot-access-token`) and referenced by the API setting `HUBSPOT_ACCESS_TOKEN`. Never in code, logs or tickets. |
| 2 | Ticket pipeline id | `HUBSPOT_TICKET_PIPELINE_ID` |
| 3 | Initial stage id | `HUBSPOT_TICKET_STAGE_ID` |
| 4 | Routing owner (optional) | `HUBSPOT_TICKET_OWNER_ID` (numeric owner id) |
| 5 | Custom ticket property `portal_request_reference` (single-line text, **unique values**) | See the administrator steps below. Without it every create is rejected; with it but without unique values the setup check reports "Needs attention" and not ready. |
| 6 | **Isolated UAT destination** | A HubSpot test account, or a pipeline nobody works operationally, so UAT tickets never reach the real queue. |
| 7 | Confirmation that no workflow on the chosen pipeline emails the associated contact | v2.21.0 associates the requester's Contact/Company (exact matches only). |
| 8 | Who receives the first Prod verification ticket | For the go-live check. |

## Activation per environment (each step needs approval)

| Env | Settings | Gate |
|---|---|---|
| Dev | `HUBSPOT_TRANSPORT=null` (default) | Live only for the approved controlled test window (checklist below). Dev refuses `hubspot` unless `HUBSPOT_ALLOW_IN_DEV=true`. |
| UAT | `HUBSPOT_TRANSPORT=hubspot` plus the token (Key Vault reference), pipeline, stage, reference property, `HUBSPOT_TEST_TICKETS=true` and `HUBSPOT_LIVE_REQUESTERS` (the named UAT testers) for the **UAT test destination** | Gate 6: internal named requesters only. Business acceptance runs with `HUBSPOT_TRANSPORT=null` (requests recorded only); any live UAT ticket needs its own approval and counts against the **2-ticket limit**. Timeout / uncertain-outcome handling is covered by mocked automated tests, never by live tickets. |
| Prod | Same, with the approved production values. Deploy with `MERCHANDISE_REQUESTS_ENABLED=false`, then enable after approval. | Gate 7: go-live verification without a synthetic ticket where possible (setup check Ready, first genuine request observed, 24 h monitoring). A Prod test ticket, if approved, counts against the 2-ticket limit. |

The API refuses to start with `HUBSPOT_TRANSPORT=hubspot` if the token, pipeline or stage is missing, or —
outside prod — if `HUBSPOT_TEST_TICKETS` is not true or `HUBSPOT_LIVE_REQUESTERS` is empty (fail-closed).
`HUBSPOT_LIVE_REQUESTERS` is refused in prod.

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
(Superseded: v2.21.0 adds Contact/Company association — see below.)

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
Re-checked read-only 2026-11-20 (secret version `b046f9eb…`): unchanged; 0 tickets carry an `MR-`
reference or "Merchandise" in the subject.

### Recommended destination: a dedicated "Branded Merchandise Requests" pipeline

A dedicated pipeline is not technically required — any open stage works — but it is recommended:

- **No unintended customer emails.** The portal links each ticket to the requester's Contact. Any
  HubSpot workflow, SLA or auto-reply attached to an existing pipeline (e.g. Customer Support) could
  then email that customer. The portal's key cannot read workflows (`automation` is not granted), so
  this cannot be ruled out from the portal side; a new pipeline has no workflows until someone adds
  them.
- **Clean reporting.** Merchandise requests are fulfilment orders, not support cases; mixing them into
  Customer Support would distort its queue, SLA and reporting.
- **Safe controlled test.** The single DEV test ticket lands somewhere isolated and easy to find.
- **Back of House Internal Requests is not suitable as-is** — its stage states are inconsistent (see
  table above).

Suggested stages (HubSpot admin's choice): **New** (open — the portal's initial stage) → In Progress →
Waiting on Client → Ordered → **Completed** (closed). After creating it, send the pipeline id and the
New stage id; they go into `HUBSPOT_TICKET_PIPELINE_ID` / `HUBSPOT_TICKET_STAGE_ID` and the setup check
confirms them. Pipeline creation is subject to the HubSpot subscription's pipeline limit (the portal
already has four ticket pipelines). Fallback if a new pipeline is not possible: Customer Support
Requests Pipeline (`0`) / New/Open (`1`), after the admin confirms no workflow on it emails the
associated contact.

### Reference property — required before enabling ticket creation

`HUBSPOT_REQUEST_REFERENCE_PROPERTY` defaults to `portal_request_reference`, which **does not exist** in
the portal (re-checked 2026-11-20: HTTP 404 `OBJECT_NOT_FOUND`); HubSpot would reject every ticket
create (HTTP 400) until it does. The portal key deliberately cannot create properties
(`crm.schemas.tickets.write` not granted).

**HubSpot administrator steps (recommended option):**

1. In HubSpot, click the **Settings** (gear) icon → **Data Management** → **Properties**.
2. Choose the **Ticket** object (object selector at the top), then click **Create property**.
3. **Label:** `Portal Request Reference`. HubSpot derives an internal name from the label — open its
   internal-name option and make sure it is **exactly** `portal_request_reference` (lower case,
   underscores). The internal name cannot be changed after creation.
4. **Group:** Ticket information. **Description:** "Customer Portal V2 merchandise request reference
   (MR-XXXXXXXX). Set by the portal; do not edit."
5. **Field type:** Single-line text.
6. **Rules:** tick **Require unique values for this property**. HubSpot only offers this while the
   property is being created, so it must be set now. Leave "Show in forms" off.
7. Click **Create**.

(Menu labels may differ slightly as HubSpot updates its UI; what matters is the internal name, the
single-line text type and unique values.) Then, in Management → Merchandise Requests → **Check
HubSpot setup**, the reference property line should read "Pass — … exists, single-line text, unique values
enforced". "Needs attention" means unique values were not ticked: delete and recreate the property before any
ticket uses it.

Effect: HubSpot itself rejects a second ticket with the same reference — a server-side duplicate guard
on top of the portal's idempotency key and claim — and reconciliation searches the property exactly.
If an operator ever wrongly releases an uncertain request whose ticket did exist, the retry is
rejected and recorded as failed rather than creating a duplicate; the operator then uses **Link
ticket**.

Alternative: set `HUBSPOT_REQUEST_REFERENCE_PROPERTY=` (empty). The reference stays in the subject and
body and reconciliation searches the subject instead (less precise; no server-side duplicate guard).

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
/api/v1/admin/merchandise-requests/hubspot-check`, `merchandise_requests.view`). It uses the
environment's own credential, sends GET requests only, never returns the credential, and works while
`HUBSPOT_TRANSPORT=null` — run it before enabling ticket creation and as the post-deploy smoke check.

| Check | PASS when | Otherwise |
|---|---|---|
| Credential | HubSpot accepts the token | FAIL (remaining checks are skipped) |
| HubSpot account | portal equals `HUBSPOT_EXPECTED_PORTAL_ID` | FAIL on mismatch; Not configured if unset |
| Ticket pipeline | `HUBSPOT_TICKET_PIPELINE_ID` exists and is readable | FAIL / Not configured |
| Initial stage | stage belongs to that pipeline and is an open stage | FAIL / Not configured |
| Default owner | owner exists | FAIL; Not configured (optional — tickets unassigned) |
| Reference property | exists, **single-line text**, writable, **unique values** | **Needs attention** (WARN) if it exists without unique values; FAIL if missing, another type, read-only or calculated; Not configured if the setting is blank |

**Ready** is shown only when credential, account, pipeline, stage and reference property are all PASS
and the owner is PASS or Not configured. A property without unique values is never reported as ready.
In DEV, a PASS on the pipeline also proves the API has loaded the dedicated Service Key — the old shared
token cannot read ticket pipelines.

### Controlled live test — who can create a ticket (v2.21.0)

Only the merchandise **submit** endpoint creates tickets (reconcile only searches; Link ticket only
stores an id). While the live transport is on outside prod, the API applies `HUBSPOT_LIVE_REQUESTERS`:

- a request from a listed email (exact, case-insensitive) goes to HubSpot, marked as a test;
- a request from **anyone else is recorded only** (`RECORDED_ONLY`, audit transport
  `null_requester_not_allowed`), is never sent later, and the requester sees "HubSpot submission is
  disabled" — on the form beforehand and in the result;
- the API will not start with the live transport outside prod unless the list is non-empty, so an
  unrestricted window cannot be configured by mistake; the setup check shows how many requesters are
  listed (never the emails).

The list does not limit how many tickets the listed tester creates: the 2-ticket ceiling is enforced by
the procedure below (one submission, ledger entry first, window closed immediately).

**Two-ticket limit — applies across DEV, UAT and Production combined, including failed and uncertain
attempts.** Every create attempt is an entry in the ledger, whatever its outcome. The plan uses **one**
attempt (DEV); the second is a reserve that needs its own explicit approval, its own `INTENDED` entry
and a fresh window. Nothing in UAT or Production may use it without that approval.

**Tester (verified against the code, v2.24.0):**

- `merchandise_requests.submit` is a **baseline** permission: every active portal user has it; no role
  grant is needed.
- The tester needs an **active Client User or Client Manager relationship** (directly or via the
  portal's assignment screens) to a client that is **active, `classification = external` and not the
  internal bench** (`app/services/client_services.py`). Internal clients such as Dijital Team are
  **not eligible** — the client will be a real external client, named in the ticket body, which is
  why every DEV ticket is marked `[TEST - CUSTOMER PORTAL V2]`.
- The tester must be signed in as themselves — **View-As refuses submission**.
- Use an **internal staff mailbox** (a Dijital Team person). The Contact/Company link is derived from the
  tester's *own* email: it links the tester's HubSpot Contact and that Contact's single Company (normally
  Dijital Team), never the portal client, so nothing attaches to a customer's timeline. Before the window,
  a read-only Contact search confirms the tester's email matches **exactly one** HubSpot Contact with
  **exactly one** Company; otherwise the link is recorded as `no_match` / `ambiguous` and the association
  write stays unverified.
- The same email goes into `HUBSPOT_LIVE_REQUESTERS` (exact, case-insensitive).

### DEV configuration checklist

Every step changes Azure settings and needs explicit approval. Each settings change restarts the API:
poll `/api/v1/version` and the setup check instead of waiting a fixed time, and never run a settings
change while a deployment is in progress.

**A. Prerequisites (no Azure change)**

- [ ] HubSpot admin has created the merchandise pipeline and sent the pipeline id and the initial
      ("New") stage id.
- [ ] HubSpot admin has created `portal_request_reference` exactly as above and confirmed no workflow on
      the pipeline emails the associated contact.
- [ ] v2.21.0 is merged and deployed to DEV (`/api/v1/version` shows 2.21.0 with the expected commit).
- [ ] The tester's email and portal Client relationship are agreed.
- [ ] Ledger: `counted_against_limit` is still 0 (re-read before continuing).

**B. Destination settings — transport stays `null` (one settings change)**

| Setting | Value |
|---|---|
| `HUBSPOT_TRANSPORT` | `null` (unchanged) |
| `HUBSPOT_ACCESS_TOKEN` | unchanged versionless Key Vault reference (`kv-dt-next-portal-dev/hubspot-access-token`) |
| `HUBSPOT_EXPECTED_PORTAL_ID` | `24039514` |
| `HUBSPOT_TICKET_PIPELINE_ID` | id from the HubSpot admin |
| `HUBSPOT_TICKET_STAGE_ID` | initial stage id from the HubSpot admin |
| `HUBSPOT_TICKET_OWNER_ID` | only if a default owner was chosen |
| `HUBSPOT_REQUEST_REFERENCE_PROPERTY` | not set (default `portal_request_reference`) |
| `HUBSPOT_LINK_RECORDS` | not set (default `true`) |

- [ ] Check HubSpot setup shows **Ready**, ticket creation "off". Stop here if anything else.

Status 2026-11-23: **A** done except the tester, **B** applied and verified READY (pipeline
`969201557`, stage `1496796294`; see the release log).

**C. One-ticket test window (separate approval)**

*Before opening the window*

- [ ] Ledger re-read: `counted_against_limit` = 0, `attempts` empty.
- [ ] HubSpot admin has confirmed in writing: no account-wide ticket workflow ("all pipelines" /
      "ticket created") emails or texts the contact; feedback / satisfaction surveys sent "when a ticket
      is closed" exclude Branded Merchandise Requests; SLA and assignment notifications are internal only.
      (The portal key cannot read workflows or surveys.)
- [ ] Tester named and eligible (see **Tester** above); read-only Contact search: exactly one Contact,
      exactly one Company.
- [ ] Read-only verification (`tmp/hubspot-tools/verify_destination.py`) still READY; Management →
      Merchandise Requests → **Check HubSpot setup** shows **Ready** for a signed-in admin.
- [ ] Baseline taken: HubSpot ticket count in pipeline `969201557` = 0.
- [ ] `ENABLE_BAMBOO_SYNC_WRITES=false`, `BAMBOO_SYNC_SCHEDULER_ENABLED=false`, no deployment in progress.

*Open the window (one settings change)*

| Setting | Value |
|---|---|
| `HUBSPOT_LIVE_REQUESTERS` | the single tester email |
| `HUBSPOT_TEST_TICKETS` | `true` |
| `HUBSPOT_ALLOW_IN_DEV` | `true` |
| `HUBSPOT_TRANSPORT` | `hubspot` |

- [ ] Wait for the restart by polling `/api/v1/version` and health, then the container log; Check HubSpot
      setup shows ticket creation **on**, tickets marked as tests, limited to **1** named requester.
- [ ] Ledger + register: attempt 1 written as `INTENDED` (time, tester, environment) **before** submitting.

*The single submission*

- [ ] Tester opens Client Services → Merchandise, chooses the eligible client and one item, comment
      `Integration validation only - Customer Portal V2`, presses **Submit once**, and then submits
      **nothing else** — no second form, no retry, no back-and-resubmit. (A new form has a new
      idempotency key, so a second press after success would create ticket 2.)
- [ ] Result shown: `SUBMITTED` with a reference `MR-XXXXXXXX` → go to the close step **immediately**.
      `UNCERTAIN` → do not resubmit; an admin reconciles (search only) after closing. `FAILED` → do not
      resubmit; close and report (a retry would be attempt 2 and needs separate approval).

*Close the window immediately* — see **Rollback** below (the same steps).

*Verify (read-only, after closing)*

- [ ] **Ticket created:** exactly **1** ticket in pipeline `969201557`; subject
      `[TEST - CUSTOMER PORTAL V2] Merchandise Request | {Client} | {Item} | MR-XXXXXXXX`; content starts
      with the integration-validation banner and has the REQUEST / CLIENT COMPANY / REQUESTER /
      MERCHANDISE / ARTWORK sections.
- [ ] **Pipeline / stage:** `hs_pipeline` = `969201557`, `hs_pipeline_stage` = `1496796294` (New, open);
      owner unassigned unless an owner was configured.
- [ ] **Unique reference:** `portal_request_reference` = the portal's `MR-XXXXXXXX`; a HubSpot search on
      that property returns **exactly 1** ticket; the portal request row shows the same `hubspot_ticket_id`.
- [ ] **Associations:** the ticket is associated with the tester's Contact (type 16) and that Contact's
      Company (type 339); audit event `merchandise_request.hubspot_linked` records `linked` / `linked`
      (or the exact reason — `no_match`, `ambiguous`, `failed` — which is reported, not retried).
- [ ] **Duplicate prevention:** exactly one `merchandise_request.submitted` audit event and
      `attempt_count = 1` for the request; HubSpot ticket count in the pipeline went 0 → 1; no other
      request rows from the tester during the window. HubSpot's unique-value rejection itself is **not**
      exercised live (it would need a second create) — it is covered by the verified property setting
      and the mocked tests.
- [ ] **No external email:** the tester and the HubSpot admin confirm no email reached the Contact.
- [ ] Ledger + register: attempt 1 → `CREATED` (or `FAILED` / `UNCERTAIN`) with the HubSpot ticket id;
      release log updated. **Do not delete the test ticket**; move it to Completed only if the admin has
      confirmed the closed-ticket survey exclusion.

**D. Rollback — stop HubSpot ticket sending immediately**

Use at the end of the window, or at once if anything unexpected happens (wrong pipeline, an email to a
customer, an unexpected second ticket, any error):

1. **Tell the tester to stop submitting** — the switch-off below restarts the API, and the old process
   can keep serving for about 1–2 minutes until the new one is up.
2. One settings change on the DEV API: `HUBSPOT_TRANSPORT=null`, and remove `HUBSPOT_ALLOW_IN_DEV` and
   `HUBSPOT_LIVE_REQUESTERS` (`HUBSPOT_TEST_TICKETS=true` may stay). From then on every request is
   recorded only.
3. If ticket creation must stop **and** the service should disappear: also `MERCHANDISE_REQUESTS_ENABLED=false`
   (the endpoints return 404).
4. Confirm the restart (version + health polling and a new process in the container log), then Check
   HubSpot setup shows ticket creation **off**.
5. Never delete or bulk-edit tickets in HubSpot as a "rollback"; record what happened in the ledger,
   register and release log, and report.

Re-opening a window (attempt 2) needs its own explicit approval.
