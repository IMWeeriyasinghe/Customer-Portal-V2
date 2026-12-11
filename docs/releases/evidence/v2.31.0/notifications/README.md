# v2.31.0 leave approval notifications - evidence (synthetic data only)

Captured locally against an isolated API (`scripts/help_safe.py` `isolate()`, mail transport `null`, no BambooHR key)
seeded with synthetic people and example.com addresses. No network calls to BambooHR, Graph, HubSpot or mail.

| File | What it shows |
| --- | --- |
| 01-desktop-badge-and-new-indicator.png | Leave nav "5", Leave Approvals tab "5 pending" + "3 new", header bell "3" |
| 02-desktop-notification-dropdown.png | Bell dropdown: New items, client, leave type, dates, duration, time, status; a resolved (Approved) item; Mark all as read |
| 03-mobile-leave-approvals.png | Same page at 390 px |
| 04-mobile-notification-dropdown.png | Full-width dropdown on mobile |
| 05-view-as-preview-read-only.png | Super Administrator viewing as the Client Manager: target's list labelled "Preview - read only", no Mark all as read (POST /leave/notifications/read returned 403) |
| 06-email-rendered.png, email.html, email.txt, email-preview.html | "Customer Portal \| New Leave Request Awaiting Approval", "Dear Yasiru,", details and Review Leave Request button (`email-preview.html` inlines the logo for viewing; `email.html` is the sent body with `cid:` logo) |

Baseline count after first activation: PortalRuntimeConfig `leave_approval_notification_baseline`
(`baseline_rows`, `at`) for email and `leave_approval_inbox_baseline` for in-app, or
`SELECT COUNT(*) FROM leave_approval_notifications WHERE status = 'baseline'` /
`SELECT COUNT(*) FROM leave_approval_inbox WHERE baseline = 1`.
