# Product Tour — feature coverage matrix

Derived from `docs/ENVIRONMENT_RELEASES.md`'s Current table (the UAT/Production
baseline is v2.13.2 as of 2026-10-13) and the current tour definitions in
`apps/web/lib/tours/definitions/`. The Product Tour framework itself (v2.14.0)
is Dev-only and not yet in the UAT/Production baseline, so it is listed here
for completeness but doesn't require a "what's new" tour about itself (new
users meet it through the onboarding tours directly).

| Feature | Released in | Affected user type / permission | Route / tab | `data-tour` target | Existing coverage | Action required |
|---|---|---|---|---|---|---|
| Entra Directory Match (real Graph sync, matching, refresh button) | 2.13.0–2.13.2 (UAT/Prod baseline) | Portal Admin / `portal_invitations.manage` | `/admin?tab=invitations` | `invitations-refresh-directory`, `invitations-entra-match-filter` | **No** | **Done this round** — added `release-2.13.0-entra-directory-match` |
| Access Lookup | 2.10.0 (UAT/Prod baseline) | Any `access_lookup.view` holder | `/admin?tab=team` | `access-lookup` | Yes — `release-2.10.0-team-visibility` | None |
| Team Assignments + Exclusions | 2.10.0 (UAT/Prod baseline) | `team_assignments.view`/`.manage_exclusions` | `/admin?tab=team` | `team-assignments`, `team-assignments-exclusions` | Yes — `release-2.10.0-team-visibility` | None |
| Access Lookup initial-options preload | 2.11.0 (UAT/Prod baseline) | Same as Access Lookup | `/admin?tab=team` | `access-lookup` (same target, no new UI surface) | Yes (same tour, covers the feature's location — the preload itself is an invisible behind-the-scenes improvement, nothing new to point at) | None |
| Portal Invitations (send/resend/revoke, eligible recipients) | 2.3.0 (UAT/Prod baseline, predates the tour framework) | `portal_invitations.manage` | `/admin?tab=invitations` | *(no dedicated send/resend target yet)* | Partial — the new Entra tour above visits this screen but doesn't narrate the send/resend flow itself | Not addressed this round (out of this round's explicit scope - Entra Match was the named gap); candidate for a future `release-2.3.0-portal-invitations` catch-up tour if desired |
| Granular RBAC / Access & Relationships / delegated roles | 2.2.0–2.3.0 (UAT/Prod baseline, predates the tour framework) | Portal Admin + delegated roles | `/admin?tab=access` | *(no dedicated tour target yet)* | No dedicated tour | Covered in the User Guide (`access-relationships` doc section); not addressed as a tour this round - pre-dates the tour framework by over a year, lower priority than the two genuinely recent gaps |
| Guided Product Tours + User Guide (this framework itself) | 2.14.0 (Dev only, not yet in UAT/Prod baseline) | Everyone | n/a | n/a | N/A - a tour about tours isn't meaningful; new users meet it via the onboarding tours directly | None |

## What this round actually fixed

The only **genuinely new, currently-undocumented** feature already live in the
UAT/Production baseline (2.13.2) with zero tour coverage was **Entra Directory
Match** - confirmed by cross-referencing the Current table's Dev/UAT/Prod rows
(all three report `2.13.2`) against the tour definitions that existed before
this round (`release-2.10.0-team-visibility` only). `release-2.13.0-entra-directory-match`
closes that gap: it navigates to Portal Invitations, highlights Refresh
directory and the Entra match filter, and explains all four match states
(Matched by ID / Matched by email / Not checked / None).

Two older features (Portal Invitations' core send/resend flow, and the
2.2.0/2.3.0 RBAC work) predate the tour framework's existence by roughly a
year and have no dedicated tour. They're flagged here rather than silently
left out, but adding tours for them is a deliberate scope decision for a
future round, not something done automatically by this pass - they are
already covered in the User Guide.

## Automated verification

`apps/web/__tests__/tours.targetCoverage.test.ts` statically asserts every
shipped tour step's `target` exists somewhere in the app source (including
the two dynamically-generated target sets - `Sidebar.tsx`'s nav map and
`AdminView.tsx`'s per-tab `admin-${id}` targets) and every step's `route`
points at a real app route. It fails loudly if a future UI change removes a
`data-tour` attribute a tour still depends on.
