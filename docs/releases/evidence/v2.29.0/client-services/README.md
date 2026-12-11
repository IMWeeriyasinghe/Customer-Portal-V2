# v2.29.0 evidence: Portal Super Administrator in Client Services

Captured 2026-12-11 on a local, isolated stack. The API ran through `scripts/help_safe.py`
on a new SQLite database seeded with `database/seed/seed_dev.py` and
`database/seed/seed_help_examples.py`. A synthetic `super.admin@dijitalteam.example` was added,
holding only the `portal_super_administrator` role (no legacy `is_portal_admin` flag). The
web app was `next dev` in dev-identity mode. HubSpot transport was null, and no ticket or email
was sent. All people and clients are synthetic.

| File | Shows |
| --- | --- |
| 01-super-admin-client-services-landing.png | The Super Administrator sees the Client Services hub, including Merchandise Requests ("3 clients") |
| 02-super-admin-new-request-client-selector.png | New Request shows a Client selector with the Super Administrator hint. Nothing is pre-selected |
| 03-super-admin-client-required.png | Submitting without a client is refused with "Choose the client this request is for." |
| 04-super-admin-request-recorded.png | The request is recorded for the chosen client (Beta Logistics) |
| 05-super-admin-my-requests.png | My Requests lists the Super Administrator's own request |
| 06-super-admin-catalogue-admin.png | Management > Merchandise Catalogue (admin management) |
| 07-super-admin-brochures-management.png | Management > Client Documents (Brochures & Documents management) |
| 08-super-admin-request-history.png | Management > Merchandise Requests history. The new request is attributed to "Super Administrator (Synthetic)" for Beta Logistics |
| 09-ordinary-admin-merchandise-unchanged.png | An ordinary Portal Administrator still sees the existing empty state (unchanged by design) |
| 10-client-user-new-request-unchanged.png | A single-client Client User sees no selector (unchanged) |
