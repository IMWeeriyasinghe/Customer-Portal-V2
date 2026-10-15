# Product Tour — feature coverage matrix

Derived from `docs/releases/ENVIRONMENT_RELEASES.md`'s Current table (the UAT/Production
baseline is v2.13.2 as of 2026-10-13), the current tour definitions in
`apps/web/lib/tours/definitions/`, and `apps/web/lib/docs/sections/` (the User
Guide's own structured source). The Product Tour framework itself (v2.14.0) is
Dev-only and not yet in the UAT/Production baseline.

| Feature | Release | Role / permission | Route | Tab/sub-tab | `data-tour` target | Onboarding coverage | What's New coverage | User Guide coverage | Action required |
|---|---|---|---|---|---|---|---|---|---|
| Dashboard | baseline | Everyone | `/` | — | `nav-dashboard`, `dashboard-hero` | Yes (all 4 onboarding tours) | — | Yes (`dashboard`, with screenshot) | None |
| Assigned Team | baseline | Everyone | `/staff` | — | `nav-staff`, `staff-table` | Yes | — | Yes (`assigned-team`, with screenshot) | None |
| Leave | baseline | Everyone | `/leave` | — | `nav-leave`, `leave-balances` | Yes | — | Yes (`leave`, with screenshot) | None |
| Calendar | baseline | Everyone | `/calendar` | — | `nav-calendar` | Yes | — | Yes (`calendar`, with screenshot) | None |
| Access Lookup | 2.10.0 (UAT/Prod baseline) | `access_lookup.view` | `/admin?tab=team` | Team Assignments | `access-lookup` | Portal Admin onboarding visits Management generally, not this control specifically | Yes — `release-2.10.0-team-visibility` | Yes (`access-lookup`, with screenshot) | None |
| Team Assignments + Exclusions | 2.10.0 (UAT/Prod baseline) | `team_assignments.*` | `/admin?tab=team` | Team Assignments | `team-assignments`, `team-assignments-exclusions` | Same as above | Yes — `release-2.10.0-team-visibility` | Yes (`team-assignments`, `team-exclusions`; `team-assignments` has a screenshot) | None |
| Entra Directory Match | 2.13.0–2.13.2 (UAT/Prod baseline) | `portal_invitations.manage` | `/admin?tab=invitations` | Portal Invitations | `invitations-refresh-directory`, `invitations-entra-match-filter` | No | Yes — `release-2.13.0-entra-directory-match` (added round 3) | Yes (`entra-match`, with screenshot) | None |
| Portal Invitations send/resend/revoke | 2.3.0 (UAT/Prod baseline, predates the tour framework) | `portal_invitations.manage` | `/admin?tab=invitations` | Portal Invitations | *(no dedicated send/resend target)* | No | Visited by the Entra tour, but the send/resend/revoke flow itself isn't narrated | Yes (`portal-invitations`, with screenshot) | Reviewed per item 14 - deliberately not turned into its own guided tour this round (see below); fully covered in the User Guide instead |
| Access & Relationships | 2.2.0–2.3.0 (UAT/Prod baseline, predates the tour framework) | `access_users.*`/`access_relationships.*` | `/admin?tab=access` | Access & Relationships | *(no dedicated tour target)* | Portal Admin onboarding visits Management generally | No dedicated tour | Yes (`access-relationships`, with screenshot) | Reviewed per item 14, same reasoning as above |
| Impersonation | predates the tour framework | `impersonation.use` | `/admin?tab=impersonation` | Impersonation | *(no dedicated tour target)* | No | No | Yes (`impersonation`, **screenshot added round 7** - the earlier "seed-permission gap" theory was investigated and found wrong: `is_portal_admin` grants `ALL_PERMISSIONS` unconditionally, so the seeded admin identity always had this tab) | None |
| Dashboard Content | predates the tour framework | `dashboard_content.*` | `/admin?tab=content` | Dashboard Content | *(none)* | No | No | Yes (`dashboard-content`, screenshot added round 7) | None |
| Data Synchronization | predates the tour framework | `sync.*` | `/admin?tab=sync` | Data Synchronization | *(none)* | No | No | Yes (`data-synchronization`, screenshot added round 7) | None |
| Data Explorer | predates the tour framework | `data_explorer.view` | `/admin?tab=explorer` | Data Explorer | *(none)* | No | No | Yes (`data-explorer`, screenshot added round 7) | None |
| Audit Log | predates the tour framework | `operational_audit.view`/`security_audit.view` | `/admin?tab=audit` | Audit Log | *(none)* | No | No | Yes (`audit-log`, screenshot added round 7) | None |
| Product Tours / Help (this framework itself) | 2.14.0 (Dev only) | Everyone | n/a | n/a | `user-menu-product-tours` | n/a - a tour about tours isn't meaningful | Yes — `release-2.14.0-product-tours-help` (added the round this policy itself shipped, per item 8 of that round's spec) | Yes (`product-tours-help`, screenshot of the library panel) | None |

### Team Exclusions has no dedicated screen

`team-exclusions` (User Guide section) deliberately has no screenshot - confirmed
(round 7) it has no screen of its own to capture: Hide/Restore are inline row
actions inside the Team Assignments table, not a separate view. Not a gap.

## What's New lifecycle policy

A release tour (`type: "release"` in `lib/tours/definitions/`) only stays
eligible for auto-offer and the Product Tours / Help library while it is
"recent" - implemented once, in `lib/tours/predicate.ts`'s
`resolveEligibleTours` (the single function both the auto-offer effect and the
library panel read from), backed by the pure policy in
`lib/tours/releaseLifecycle.ts`. "Recent" means either:

1. It shipped within the last **14 days** (`WHATS_NEW_WINDOW_DAYS`), or
2. It is one of the **3 most-recently-shipped** release tours overall
   (`WHATS_NEW_MAX_COUNT`) - so a cluster of releases close together doesn't
   start dropping each other the moment the first one crosses 14 days.

Once a release tour ages out of both conditions, it stops being offered or
listed under What's New - its content is **not deleted**, it simply moves to
being permanently available only through the ordinary User Guide section it
already links via `learnMoreSectionId`. Onboarding tours (`type: "onboarding"`)
are never subject to this rule.

**To add a release tour in a future round:** give it `type: "release"` and a
real `releasedAt: "YYYY-MM-DD"` (the date it actually shipped, not the PR-open
date). Nothing else needs to change - it ages out automatically. A release
tour with no `releasedAt` is excluded entirely (never silently always-on), so
this is not optional for a `type: "release"` tour.

Covered by `apps/web/__tests__/tours.releaseLifecycle.test.ts`.

## What changed this round

**Round 4 adds no new tours.** The feature-level gaps this round's audit found
were already closed in round 3 (Entra Directory Match). What round 4 does is
the deeper review item 14 explicitly asked for: checking whether the *older*
admin features (Portal Invitations, Access & Relationships) deserve dedicated
guided tours of their own, not just User Guide coverage.

**Decision, stated explicitly rather than silently assumed:** both already have
complete, screenshot-backed User Guide sections, and Portal Invitations is
already *visited* (its container screen) by the Entra Directory Match release
tour. Building two more full dedicated tours for them is deliberately treated
as a distinct scope decision for a future round, not something this pass does
automatically - the acceptance principle for *this* round was fixing the tour
*engine* (pinning, positioning, modal behaviour, visual quality) and closing
the one genuine zero-coverage gap (Entra Match), not maximizing tour count.
This is recorded here so it's a visible decision, not an oversight.

**Screenshots**: captured for real this round via a new Playwright spec
(`e2e/product_tour_screenshots.spec.ts`) run against the local seeded `dev.db`
database - 17 of 22 planned screenshots succeeded. The 5 that didn't
(Impersonation, Dashboard Content, Data Synchronization, Data Explorer, Audit
Log) are blocked by the synthetic `admin@dijitalteam.example` seed identity
not holding those specific granular permissions locally, not by a tooling
limitation - a future pass can seed a fuller-permission admin identity, or an
operator can capture these five directly from the real Dev site.

## Automated verification

`apps/web/__tests__/tours.targetCoverage.test.ts` statically asserts every
shipped tour step's `target` exists somewhere in the app source (including
the two dynamically-generated target sets - `Sidebar.tsx`'s nav map and
`AdminView.tsx`'s per-tab `admin-${id}` targets) and every step's `route`
points at a real app route. It fails loudly if a future UI change removes a
`data-tour` attribute a tour still depends on.

`apps/web/__tests__/tours.learnMoreCoverage.test.ts` (added round 9) does the
same for `learnMoreSectionId` - every tour step that names one must point at
a real `DocSection.id`, or the Help drawer it opens would be blank.

## "Learn more" -> "Open full guide" must end the active tour

Round 9 found and fixed a real bug: clicking "Open full guide" inside the
Help drawer closed the drawer but never actually navigated - `/help` would
flash and then the browser silently stayed on (or snapped back to) the active
tour's own route. Root cause: `TourRuntimeContext`'s navigate-wait-show effect
keeps enforcing whatever route the active tour step names, on every render,
for as long as a tour is active - closing the drawer alone left the tour
itself still active, so that effect undid the navigation a moment later.

**Rule going forward**: any future "leave the guided flow" action (not just
Open full guide) must call `skip()` (or otherwise clear the active tour)
*before* navigating away, never just close whatever UI surface triggered it.
`HelpDrawer.tsx`'s `openFullGuide()` is the reference implementation.
