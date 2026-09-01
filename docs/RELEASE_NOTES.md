# Customer Portal V2 — Release Notes

| | |
|---|---|
| Release | 2026-09 (Dev/UAT/Prod parity release + custom domains) |
| Release date | 2026-09-02 |
| Prepared by | Dijital Team — portal engineering |
| Audience | Stakeholders, IT, Portal Administrators |
| Status | **Distribution ready** |

## Summary

This release brings all three environments (Dev, UAT, Production) onto the
same application build and adds a new access-management capability, a
refreshed Dashboard news experience, and branded custom domains for every
environment.

## What's new

- **Automatic Business Partner / Client Manager access.** Business
  Partners and Client Managers no longer need to be manually provisioned
  one by one — the portal now derives their access automatically from
  existing HR and client-assignment records, and keeps it current on a
  schedule. See the User Manual, Section 9 ("Roles and visibility").
- **Preview access before someone's first sign-in.** A Portal
  Administrator can now preview the portal exactly as it will appear to a
  Business Partner, Client Manager, or Diji CS user who is entitled to
  access but has never signed in yet — useful for verifying a new
  assignment before asking someone to log in. See the User Manual,
  Section 10.
- **Refreshed Dashboard news experience.** The News & Updates section on
  the Dashboard now matches the reviewed UAT design: an auto-advancing
  featured story with manual controls, pagination, and a pause option;
  plus a "Latest" list for older stories. Fully keyboard-accessible and
  respects each user's reduced-motion accessibility setting.
- **Sign-in-to-Dashboard shortcut.** Selecting the Dijital Team logo or
  "Customer Portal" wordmark from anywhere now returns you straight to
  the Dashboard.
- **Business Partner shown in your profile.** Users whose access comes
  from being a Business Partner now see that reflected in their profile
  role label, including when combined with another role.
- **Branded web addresses for every environment.** Each environment now
  has its own `dijitalteam.com` address with a valid HTTPS certificate,
  in addition to its existing Azure address:
  - Production: **https://customerportal.dijitalteam.com**
  - UAT (internal verification only): `https://customerportal-uat.dijitalteam.com`
  - Dev (internal development only): `https://customerportal-dev.dijitalteam.com`
- **Source code now on a private GitHub repository**, with a reviewed
  branch/pull-request process and automated checks on every change —
  improves change traceability and reduces the risk of an unreviewed
  change reaching Production.
- **Illustrated User Manual published** covering sign-in, navigation, the
  Dashboard, Assigned Team, Leave, Calendar, roles, the Portal Admin
  guide, troubleshooting, mobile/accessibility, support, and FAQs. See
  "Related documents" below.

## Where this is live

| Environment | Address | Status |
|---|---|---|
| Production | https://customerportal.dijitalteam.com | Live |
| UAT | https://customerportal-uat.dijitalteam.com | Live (internal verification) |
| Dev | https://customerportal-dev.dijitalteam.com | Live (internal development) |

All three run the identical, verified application build.

## What did **not** change in this release

- No change to how leave is managed — the portal remains a **view-only**
  reporting tool for leave information (see the User Manual, Section 7).
- No change to BambooHR itself — the automatic access feature above only
  changes what the *portal* shows; it never writes back to BambooHR.
- No pricing, licensing, or account-level changes.

## Known limitations / follow-ups

- **Automatic Business Partner/Client Manager access is switched on in
  Dev only for now.** It is deployed to UAT and Production but
  intentionally left dormant there pending a scheduled enablement
  decision — no behaviour change for UAT/Production users yet from this
  specific feature.
- **The User Manual is published as a v1.0 draft.** The written guidance
  is complete and verified against the released application; 12 of 14
  screenshots are still pending because they require an authenticated
  operator to capture them (no credentials were used to fabricate or
  approximate them). A follow-up capture session will complete the set.
- **Full role-based sign-in verification** (walking through each role —
  standard user, Client Manager, Business Partner, Diji CS, Portal Admin
  — end to end in a real browser) is scheduled as a follow-up and has not
  yet been performed on the new custom domains.
- Production's custom domain (`customerportal.dijitalteam.com`) is live
  and verified for HTTPS/sign-in configuration; a full team smoke-test
  pass is recommended before wide announcement.

## Related documents

- User Manual: `docs/USER_MANUAL.md` (+ Word/PDF handover copies)
- Environment Release Record: `docs/ENVIRONMENT_RELEASES.md`
- Technical Handover: `docs/TECHNICAL_HANDOVER.md`
- Custom domain configuration: `docs/CUSTOM_DOMAIN_SETUP.md`

## Support

Contact the designated Dijital Team application support channel with any
questions or issues arising from this release.
