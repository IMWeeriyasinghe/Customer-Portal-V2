# Customer Portal V2 — Release Notes v2.24.0

| | |
|---|---|
| **Release** | v2.24.0 — consolidated promotion of v2.15.1 to v2.24.0 to UAT and Production |
| **Release date** | 2026-11-25 |
| **Prepared by** | Dijital Team IT (release executed with Claude Code) |
| **Audience** | Portal administrators, Client Managers, Client Users, Dijital Team staff, IT |
| **Status** | Technical verification complete. **Authenticated business acceptance (UAT) is still to be done by people.** See "Known limitations". |

## Summary

UAT and Production moved from v2.15.0 to v2.24.0, which brings together thirteen releases that had been running
only on Dev. Customers with a Client User or Client Manager relationship gain a **Client Services** area with
brochures and documents for their client. Everyone gains a **What's New** page with search and "New for you"
notifications. Administrators gain document management, a merchandise catalogue and the HubSpot setup check.
**Merchandise requests are switched off in Production** until HubSpot ticket creation is configured and
signed off; in UAT they run in "recorded only" mode and no HubSpot ticket is created in either environment.

## What's new

- **Client Services.** A single "Client Services" entry in the sidebar opens a hub with a card for each service
  available to you. Services are shown only for clients you have an active relationship with. (v2.16.0, v2.19.1)
- **Brochures & Documents.** View and download brochures and documents your Dijital Team has published for
  your client. Administrators upload, rename, replace and remove them in Management → Client Documents. (v2.16.0, v2.18.0)
- **Branded Merchandise (UAT only for now).** Request standard, custom or catalogue-based branded merchandise,
  with sizes, colours, measurements and optional artwork. Administrators manage the catalogue in Management →
  Merchandise Catalogue and review requests in Management → Merchandise Requests. (v2.17.0–v2.20.0)
- **Read-only previews for administrators.** View-As now shows Client Services exactly as the customer would see
  it, without being able to submit. (v2.18.0, v2.19.0)
- **What's New.** A dedicated page (Help → What's New, and a sidebar entry) with a "New" badge, a dismissible
  Dashboard card, search, and a "New for you" view of updates that apply to your role. Updates stay marked New
  until you acknowledge them. (v2.22.0–v2.24.0)
- **Access consistency.** The Effective Access catalogue classifies every permission uniformly. (v2.15.1)
- **HubSpot setup check (administrators, only when merchandise is enabled).** A read-only check of the HubSpot
  account, ticket pipeline, stage and reference property, plus automatic Contact/Company linking of tickets
  once ticket creation is switched on. (v2.20.1, v2.21.0)

## Where this is live

| Environment | Address | Status |
|---|---|---|
| Dev | app-dt-next-customer-portal-web-dev (platform host) | v2.24.0, verified |
| UAT | https://customerportal-uat.dijitalteam.com | see `ENVIRONMENT_RELEASES.md` |
| Production | https://customerportal.dijitalteam.com | see `ENVIRONMENT_RELEASES.md` |

## What did not change

- Existing leave, TOIL, calendar, dashboard, Assigned Team and Management behaviour, access rules and customer
  data. The database changes are additive (new tables and permissions only); no existing row was modified.
- BambooHR synchronisation settings in UAT and Production are exactly as before.
- No invitation or other external email is sent by this release.

## Known limitations / follow-ups

- **Merchandise requests are disabled in Production** (`MERCHANDISE_REQUESTS_ENABLED=false`) because HubSpot ticket
  creation is not yet live: a customer's request would otherwise be saved but never reach Dijital Team. The same
  switch also hides Management → Merchandise Catalogue / Requests and the setup check in Production. To enable:
  finish the controlled HubSpot test (see `docs/integrations/hubspot/MERCHANDISE_HUBSPOT_SETUP.md`), set the
  Production HubSpot destination settings and credential, then remove the disable switch.
- **UAT merchandise is "recorded only"**: requests are saved and shown in the Management log; the form states
  clearly that no HubSpot ticket is created. Nothing is sent to HubSpot from UAT or Production.
- **What's New "New" badges** apply to releases newer than 2.21.0 (the What's New and What's New search features).
  The Client Services features from 2.16.0–2.20.0 appear in the What's New history but are not flagged as New,
  by the notification design in `app/whats_new/service.py`.
- The What's New catalogue still lists these releases with Dev dates only; UAT/Production dates for 2.16.0–2.22.0
  can be added in a later release (see `docs/releases/WHATS_NEW_AUTHORING.md`).
- Automated technical verification does not replace business-user acceptance. No signed-in browser testing was
  performed by the release process.

## Traceability

Release commit `bbda01c0eabeb7e9df9f1b09f5501a6be948de90` (v2.24.0, Alembic head `a3b4c5d6e7f8`), promoted unchanged
from Dev. Scope: v2.15.1, v2.16.0, v2.17.0, v2.17.1, v2.18.0, v2.19.0, v2.19.1, v2.20.0, v2.20.1, v2.21.0, v2.22.0,
v2.23.0, v2.24.0. Full evidence: `docs/releases/ENVIRONMENT_RELEASES.md`.
