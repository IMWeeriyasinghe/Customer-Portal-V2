# v2.28.0 Team Member Leave Approval: UI evidence (remediation R2)

Captured 2026-12-10 on a local production build (`next build` and `next start`) against a local API. The API ran under
`scripts/help_safe.py` with a fresh SQLite database, `seed_dev.py` and the demo seed. BambooHR was an in-memory fake, so
no network, mail or live system was used. Every person, client and email address is synthetic (`*.example`). The demo
seed adds one multi-client team member (Tharindu Perera: Acme Corp and Beta Logistics). Every leave request has
`client_id` NULL, so the Client column has to come from current client assignments.

Each image was opened and checked individually.

| File | View | Verified |
|---|---|---|
| 01-leave-approvals-tab-client.png | Client User (Acme), /leave | "Leave Approvals 12" tab next to Overview; nav badge 12 |
| 02-pending-overview-client.png | Pending list | Summary chips (Pending 12 / Approved 3 / Rejected 1, 90-day window), 10 per page, page 1 of 2, only Acme team members; no Client column because the user has one client; Back of House request (Kasun) absent |
| 03-search-filter.png | Name search "Dilani" | Only the two Dilani Gunawardena requests |
| 04-review-drawer.png | Review drawer | Title and "Pending approval" badge visible above the app header; Client Acme Corp; optional note; Approve / Reject |
| 05-approve-confirmation.png | Approve confirmation | "Approve this leave request?" with final-decision warning; Cancel / Yes, approve |
| 06-reject-confirmation.png | Reject confirmation | "Reject this leave request?"; Cancel / Yes, reject |
| 07a-approved-outcome.png | After approval | Badge "Approved"; "Decided: In the portal by Client User - Acme" (definitive 2xx, so the actor is confirmed); success banner; counts 11 / 4 |
| 07b-rejected-outcome.png | After rejection | Badge "Rejected"; actor shown; counts 10 / Rejected 2 |
| 08-approval-history-approved.png | Approved filter | 4 approved rows with View (not Review) actions |
| 08b-approval-history-rejected.png | Rejected filter | 2 rejected rows |
| 09-dashboard-tile.png | Dashboard | "Team Member Leave Approval: 10 leave requests are waiting for your approval. Review" |
| 10-nav-badge.png | Sidebar | Leave badge 10 |
| 11-super-admin-global.png | Portal Super Administrator | Client column and filter shown; every row has a client resolved from current assignments (`client_id` is NULL); multi-client row shows "Acme Corp +1"; Beta rows included; no Back of House row |
| 11a-super-admin-multi-client-drawer.png | Super Admin drawer | "Clients: Acme Corp, Beta Logistics"; Approve / Reject available |
| 11b-ordinary-admin-no-approvals.png | Ordinary Portal Administrator, /leave | No Leave Approvals tab and no Leave badge |
| 13-view-as-read-only.png | Admin viewing as Client User | View-As banner; no Leave Approvals tab and no badge (no actionable indicators during View-As) |
| 14-dark-mode.png | OS dark color scheme | **Dark mode: not applicable.** The Customer Portal has no dark theme and none is introduced in this release; this only shows the light theme stays legible when the OS prefers dark. Not a dark-mode verification. |
| 15a-mobile-list.png | 390 px list | Stacked filters; the table scrolls horizontally |
| 15b-mobile-drawer.png | 390 px drawer | Full-screen drawer with the title and status visible; Approve / Reject reachable |
| 16a-header-approver.png | Client User (approver), /leave | Header: "You can approve or reject pending leave requests in Leave Approvals."; no "Read-only" (captured 2026-12-11 at `8bac020`) |
| 16b-header-ordinary-admin-read-only.png | Ordinary Portal Administrator | Header ends "Read-only."; no Leave Approvals tab (data panels still loading; header is the subject) |
| 16c-header-view-as-read-only.png | Admin viewing as the Client User | View-As banner; header ends "Read-only."; no Leave Approvals tab even though the target can approve |

Fixed during capture: the review drawer and the confirmation dialog rendered below the sticky app header, which hid the
drawer title and status, especially on mobile. Both are now portalled to `<body>`.
