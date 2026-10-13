/**
 * What's New lifecycle policy (pure, unit-tested, no DOM dependency).
 *
 * Business rule: What's New should mean "what shipped recently," never a
 * growing historical backlog. A release tour (`type: "release"`) stays
 * eligible - for both auto-offer and the Product Tours / Help library -
 * only while it is "recent"; once it ages out, the tour itself is no
 * longer offered or listed under What's New, but its content remains
 * permanently available in the User Guide (`lib/docs/sections/`), which
 * has no such expiry. This is the single recency rule - it is applied
 * once, inside `resolveEligibleTours` (lib/tours/predicate.ts), which
 * both the auto-offer effect and the Product Tours library already read
 * from - never duplicated at either call site.
 *
 * "Recent" is deliberately two conditions, either of which keeps a
 * release tour visible:
 *   1. It shipped within the last WHATS_NEW_WINDOW_DAYS days, OR
 *   2. It is one of the WHATS_NEW_MAX_COUNT most-recently-shipped
 *      release tours overall (so a cluster of releases a few days
 *      apart - e.g. three patches in one week - don't start dropping
 *      each other out the moment the first one crosses 14 days, which
 *      a window-only rule would do).
 *
 * To add a new release tour in a future round: give it `type: "release"`
 * and a real `releasedAt` (the date it actually shipped, not the date
 * the PR was opened). Nothing else needs to change - it ages out
 * automatically, consistently, without a developer having to remember
 * to come back and remove it later.
 */
export const WHATS_NEW_WINDOW_DAYS = 14;
export const WHATS_NEW_MAX_COUNT = 3;

export function isWithinWhatsNewWindow(releasedAt: string, now: Date = new Date(), windowDays = WHATS_NEW_WINDOW_DAYS): boolean {
  const released = new Date(`${releasedAt}T00:00:00Z`);
  if (Number.isNaN(released.getTime())) return false;
  const ageMs = now.getTime() - released.getTime();
  const ageDays = ageMs / (1000 * 60 * 60 * 24);
  return ageDays >= 0 && ageDays <= windowDays;
}

/**
 * Given every release tour's `releasedAt` (any order, missing/invalid
 * dates excluded), returns the set of `releasedAt` values that count as
 * "one of the most recent" under WHATS_NEW_MAX_COUNT - used as the
 * second half of the OR above.
 */
export function mostRecentReleaseDates(releasedAts: readonly string[], maxCount = WHATS_NEW_MAX_COUNT): ReadonlySet<string> {
  const valid = releasedAts.filter((d) => !Number.isNaN(new Date(`${d}T00:00:00Z`).getTime()));
  const sorted = [...new Set(valid)].sort((a, b) => (a < b ? 1 : a > b ? -1 : 0));
  return new Set(sorted.slice(0, maxCount));
}
