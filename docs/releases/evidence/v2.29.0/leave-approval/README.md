# v2.29.0 Team Member Leave Approval: provenance, write-back banner and synthetic DEV data

Captured 2026-12-11 on a local production build (`next build` + `next start`) against a local API run under
`scripts/help_safe.py` (fresh SQLite `wa-shots-1`, `seed_dev.py`, then the synthetic seed). Flags: Leave Approvals UI
on, BambooHR write-back **off**, synthetic data on, environment `dev`. No BambooHR client was configured at all:
synthetic decisions went through the simulated client. Every name and address is synthetic. One BambooHR-origin
example row was inserted directly for display (the sync records these only with directory evidence). Each image was
opened and checked individually.

| File | View | Verified |
|---|---|---|
| 01-approvals-writeback-disabled-banner-synthetic.png | Super Administrator, Leave Approvals | Write-back disabled banner; synthetic rows labelled "Synthetic test - BambooHR not changed"; 14 pending, page 1 of 2; new Approval Source / By column ("—" for pending) |
| 02-synthetic-review-drawer.png | Review drawer, synthetic request | Synthetic label next to status; history (submitted, last updated); Approve / Reject enabled for SYN- only |
| 04-synthetic-decision-labelled.png | After approving a synthetic request | Notice "Synthetic test request approved. Synthetic test - BambooHR not changed."; Approval source Customer Portal; approver, role, email (admin view); confirmation "Synthetic test - BambooHR not changed"; chronological history |
| 05-approvals-history-origins-admin.png | Approved filter | Mixed origins: Customer Portal (snapshot name), BambooHR ("[Synthetic] BambooHR Manager"), Approval source unverified ("Approver information unavailable") |
| 06-approvals-drawer-provenance-history-admin.png | Approved request drawer | Provenance block and history with synthetic labels |
| 07-recent-requests-approval-column-admin.png | Leave -> Recent Requests | Approval Source filter, "Name or approver…" search, Approval Source / By column; pending rows show "—" |
| 08-recent-requests-source-filter-bamboohr.png | Approval Source = BambooHR | Only the BambooHR-origin row |
| 09-recent-requests-history-drawer-bamboohr-admin.png | History drawer (admin) | BambooHR origin; "BambooHR user (last status change)" role wording; email visible to admin only |
| 11-recent-requests-client-manager-portal-source.png | Client-Wide Manager - Acme, assigned to the synthetic client | Customer Portal filter; approver names, no emails |
| 12-history-drawer-client-manager-no-email.png | Same customer, history drawer | Approver name and comment, **no email or role** |

Not included: a 390 px Recent Requests capture showed the table area blank with the BambooHR filter applied (one row,
scrolled horizontally out of view). Recorded as an open item; the column is inside the existing horizontally-scrolling
table container.

A real (non-synthetic) pending request with disabled Approve / Reject is covered by the vitest
`LeaveApprovalProvenance.test.tsx` ("shows the write-back disabled banner and disabled Approve/Reject"); DEV seed
employees have NULL department, so no real request is eligible to appear in the list.
