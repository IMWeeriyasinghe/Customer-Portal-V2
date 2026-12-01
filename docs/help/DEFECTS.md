# Findings recorded during the v2.26.0 Help Centre work

This file contains no personal data. Unless marked as fixed, each item needs separate approval.

| ID | Priority | Finding | Status |
|---|---|---|---|
| P1 | **Urgent** | A public guide screenshot (`access-relationships.png`) showed a real administrator's name and work email address, and that the account is protected. On 2026-12-01, DEV, UAT and PROD each returned an image of the same size as the repository copy, without sign-in. | Removed from the source on the feature branch, with a regression test. **Still live until each web app is redeployed without the image.** It also remains in Git history, earlier release artifacts, and any existing caches or copies. |
| D1 | **High (security)** | The invitation API does not enforce Eligible Recipients when creating or sending an invitation. This does not grant portal access. | Open. Needs a dedicated security review. Behaviour not changed. |
| D2 | Medium | `entra_unmatched` is only a label and does not block sending. | Open. Help describes the current behaviour. |
| D3 | Medium | The resend cooldown message mentions Portal Administrators, but anyone with `portal_invitations.manage` can force a resend. | Open. |
| D4 | Medium | Eligible Recipients does not check whether portal users are active. | Open. Intended rule to be confirmed. |
| D5 | Low | The What's New `merchandise` category had no API type or web label. | **Fixed**, with API and web regression tests. |
| D6 | Low | The Services hub shows cards without checking eligibility. | Open. Help recommends only services the user is eligible for. |
| D7 | Low | Local runs may report version `0.0.0`. | Not yet rechecked. Local help tooling sets `APP_VERSION` explicitly. |
| D8 | Medium | "Entra B2B invite" only records an audit event. It does not send a Microsoft invitation. | Open. Help states this clearly. |
| D9 | Low | In the local development build, the Dashboard was 518px wide on a 390px screen before the assistant was opened. | Open. Cause not yet identified; the development banner has not been ruled out. |
