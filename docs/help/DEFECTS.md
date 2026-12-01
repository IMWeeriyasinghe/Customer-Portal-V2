# Findings recorded during the v2.26.0 Help Centre work

This file contains no personal data. Unless marked as fixed, each item needs separate approval.

| ID | Priority | Finding | Status |
|---|---|---|---|
| P1 | **Urgent** | A public guide screenshot (`access-relationships.png`) showed a real administrator's name and work email address, and that the account is protected. | **Fixed on the live sites by v2.25.6** (`ebd7512`), verified in DEV, UAT and PROD on 2026-12-01: all 28 image paths returned 404 on every address checked, the folder is gone from the web servers, and regression tests are in place. **Remaining risk:** the images are still in Git history and older release packages, and caches or copies may exist elsewhere. Redeploying a release that includes them would make them public again. |
| D1 | **High (security)** | The invitation API does not enforce Eligible Recipients when creating or sending an invitation. This does not grant portal access. | Open. Needs a dedicated security review. Behaviour not changed. |
| D2 | Medium | `entra_unmatched` is only a label and does not block sending. | Open. Help describes the current behaviour. |
| D3 | Medium | The resend cooldown message mentions Portal Administrators, but anyone with `portal_invitations.manage` can force a resend. | Open. |
| D4 | Medium | Eligible Recipients does not check whether portal users are active. | Open. Intended rule to be confirmed. |
| D5 | Low | The What's New `merchandise` category had no API type or web label. | **Fixed**, with API and web regression tests. |
| D6 | Low | The Services hub shows cards without checking eligibility. | Open. Help recommends only services the user is eligible for. |
| D7 | Low | Local runs may report version `0.0.0`. | **Rechecked in v2.26.0 and confirmed.** Without `APP_VERSION`, a local run reports `0.0.0`: `_REPO_ROOT` points to `apps/`, but `VERSION` is in the folder above. Open, not changed. |
| D8 | Medium | "Entra B2B invite" only records an audit event. It does not send a Microsoft invitation. | Open. Help states this clearly. |
| D9 | Low | In the local development build, the Dashboard was 518px wide on a 390px screen before the assistant was opened. | Open. **Rechecked on a v2.26.0 production build:** the widest elements are the Dashboard summary cards, which extend to 515px. Removing the development banner does not change the width. v2.26.0 does not change `DashboardView`. |
| D10 | Low | In the Guided Tours browser test `mobile 390w`, replaying a tour at 390px wide does not show the tour card. The same test fails on unmodified `8b30d10` application code. Separate tour-card size checks pass at phone widths. | Open. Already present in v2.25.5. Cause and effect on users not yet confirmed. |
| D11 | Medium (access) | People who only have `merchandise_requests.view` can use **Check HubSpot again**, **Link a ticket** and **No ticket — allow retry**. These can change a request, but their endpoints require `view`, not `manage`. | Open. Needs a permissions review. Behaviour not changed. Help shows these steps to everyone who can use them. |
| D12 | Low (accessibility) | In Relationships, the browser test could not find the **Manager scope** dropdown by its visible label, which suggests that they are not linked for screen readers. | Open. Found while taking screenshots. Not confirmed with a screen reader. Outside the Help Centre, so not changed. |
| T1 | Low (tests) | Two Dashboard carousel tests ("renders navigation dots…" and "previous / next controls…") sometimes fail in a full parallel test run. They wait one second for the carousel to change. In one failed run, the file took 31 seconds because the computer was busy. Alone, the file passed 26 of 26 tests, five times in a row. | Open. These tests and `DashboardView` have not changed in v2.26.0, and the first failure was in the v2.25.5 baseline. A Leave test ("No rows.") also failed once in a full run and passed three times alone. |
