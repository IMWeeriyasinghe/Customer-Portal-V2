# v2.30.0 Team Member Leave Approval: request details drawer, attribution, mobile, synthetic isolation

Captured 2026-12-11 with Playwright (Chromium) against `next dev` (port 3021) and a local API (port 8021) on a fresh
SQLite database: Alembic head `af5b6c7d8e94`, `seed_dev.py`, then the synthetic seed through the API. Environment
`dev`; Leave Approvals UI on, BambooHR write-back **off**, synthetic data on, notifications off, no BambooHR client
configured. The signed-in identity is the seeded "Portal Admin (Synthetic)" with the Portal Super Administrator role
granted locally. Every name and address is synthetic or fictional seed data. For display only, two rows were added
directly to the local database: one "last status change" observation (`[Synthetic] BambooHR Manager`) on SYN-R015,
and one fictional non-synthetic pending request (LOCAL-9001, seed employee "Nadia Silva") to show the write-back
disabled state. The round "N" in the lower-left corner is the Next.js development indicator, not part of the product.
Each image was opened and checked individually.

| File | Width | What it shows |
|---|---|---|
| 01-pending-drawer-synthetic-desktop.png | 1440 | Pending synthetic request: initials, name, client, Pending approval + Synthetic badges; Request section (type + duration prominent, start/end/submitted/client); Activity; sticky Note + Approve/Reject footer |
| 02-approved-drawer-verified-portal-origin-approver-timeline.png | 1440 | Approved: Decision section with green "Customer Portal" source, approver name/role/email (admin view), decision time, comment, confirmation; timeline with sources and system markers |
| 03-rejected-drawer.png | 1440 | Rejected request, "Rejected by", same decision layout |
| 04-unverified-origin-last-modified-separate.png | 1440 | Dashed "Observed via BambooHR sync — approval source unverified"; Approved by = Approver information unavailable; "Last status change in BambooHR by" shown separately, "Not necessarily the approver" |
| 05-writeback-disabled-real-request-blocked.png | 1440 | Real (non-synthetic) pending request: write-back disabled explanation, Approve/Reject disabled |
| 06-synthetic-state-separate-counts-desktop.png | 1440 | Genuine counts Pending 1 / Approved 1 / Rejected 0 and nav badge 1; separate "Synthetic test (not counted above): 14 pending · 6 approved · 4 rejected" |
| 07-tablet-leave-approvals.png | 820 | Leave Approvals at tablet width (table, filters wrap) |
| 08-tablet-drawer.png | 820 | 520px drawer at tablet width |
| 09-tablet-recent-requests.png | 820 | Recent Requests table at tablet width |
| 10-mobile-leave-overview-balances.png | 390 | Leave overview: Pending 1 and Active team members 5 (synthetic excluded) |
| 11-mobile-recent-requests-cards.png | 390 | Recent Requests as cards (was the "blank" table) |
| 12-mobile-recent-requests-filtered.png | 390 | Cards after filtering by Approval source unverified |
| 13-mobile-recent-request-drawer.png | 390 | Full-screen details drawer from Recent Requests, unverified origin + last modified by |
| 14-mobile-leave-approvals-cards.png | 390 | Leave Approvals header, banners and synthetic controls on a phone |
| 15-mobile-pending-drawer-sticky-actions.png | 390 | Full-screen pending drawer with sticky Approve/Reject |
| 16-mobile-confirm-dialog.png | 390 | Confirm dialog (synthetic wording); cancelled, nothing submitted |

Root cause of the v2.29 "blank Recent Requests at 390px": the rows were rendered, but the 10-column table is about
1,175px wide inside a ~322px scroll box. After scrolling right (to read Approval Source) the scroll position survived
filtering and paging, leaving only "—" and a small History button in view. Fixed with a card layout below 768px and
a scroll reset on every filter/sort/page change for the table.
