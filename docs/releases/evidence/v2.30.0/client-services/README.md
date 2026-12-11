# v2.30.0 evidence: Portal Super Administrator in Client Services (Workstream C)

Captured 2026-12-11 on a local, isolated stack. The API ran through `scripts/help_safe.py` isolation
(new SQLite database, seeded with `database/seed/seed_dev.py` and `database/seed/seed_help_examples.py`,
CORS origin set to the local web port). A synthetic `super.admin@dijitalteam.example` holds only the
`portal_super_administrator` role. Five synthetic external-link documents were added. The web app was
`next dev` in dev-identity mode. All integrations were off. All people, clients and documents are synthetic.
Each view was captured at desktop (1440), tablet (820) and mobile (390) widths.

| File prefix | Shows |
| --- | --- |
| 01-super-admin-client-services-landing | Hub with Brochures & Documents and Merchandise Requests, each "3 clients" |
| 02-super-admin-brochures-global-filters | Brochures & Documents with Client and Audience filters (nothing chosen), All Clients plus Acme Corp and Beta Logistics groups |
| 03-super-admin-brochures-client-audience-filtered | Client = Acme Corp, Audience = Client-specific: only the Acme documents |
| 04-super-admin-merchandise-client-selection | New Request with the Super Administrator Client selector, "Select a client..." (no pre-selection) |
| 05-ordinary-admin-brochures-unchanged | An ordinary Portal Administrator sees only All Clients documents and no filters (unchanged) |
| 06-client-user-brochures-scoped | A Client User (Acme) sees All Clients plus Acme documents only, no filters (unchanged) |
