import { describe, expect, it } from "vitest";
import { isWithinWhatsNewWindow, mostRecentReleaseDates, WHATS_NEW_WINDOW_DAYS } from "../lib/tours/releaseLifecycle";
import { resolveEligibleTours } from "../lib/tours/predicate";
import type { TourDefinition } from "../lib/tours/types";

const NOW = new Date("2026-10-13T00:00:00Z");

describe("isWithinWhatsNewWindow", () => {
  it("is true for today", () => {
    expect(isWithinWhatsNewWindow("2026-10-13", NOW)).toBe(true);
  });
  it(`is true for exactly ${WHATS_NEW_WINDOW_DAYS} days ago`, () => {
    expect(isWithinWhatsNewWindow("2026-09-29", NOW)).toBe(true);
  });
  it(`is false for ${WHATS_NEW_WINDOW_DAYS + 1} days ago`, () => {
    expect(isWithinWhatsNewWindow("2026-09-28", NOW)).toBe(false);
  });
  it("is false for a future date (clock skew / bad data, never a false positive)", () => {
    expect(isWithinWhatsNewWindow("2026-10-20", NOW)).toBe(false);
  });
  it("is false for an unparseable date", () => {
    expect(isWithinWhatsNewWindow("not-a-date", NOW)).toBe(false);
  });
});

describe("mostRecentReleaseDates", () => {
  it("keeps only the N most recent distinct dates", () => {
    const result = mostRecentReleaseDates(["2026-01-01", "2026-06-01", "2026-10-01", "2026-09-01"], 2);
    expect(result).toEqual(new Set(["2026-10-01", "2026-09-01"]));
  });
  it("ignores unparseable dates", () => {
    const result = mostRecentReleaseDates(["2026-10-01", "garbage"], 3);
    expect(result).toEqual(new Set(["2026-10-01"]));
  });
});

describe("resolveEligibleTours: What's New lifecycle", () => {
  function releaseTour(id: string, releasedAt?: string): TourDefinition {
    return {
      tour_id: id,
      title: id,
      type: "release",
      introduced_in: "0",
      releasedAt,
      category: "whats-new",
      steps: [{ id: "s", target: "t", heading: "h", body: "b" }],
    };
  }

  it("a release tour within the window is eligible", () => {
    const result = resolveEligibleTours(undefined, [releaseTour("recent", "2026-10-05")], NOW);
    expect(result.map((t) => t.tour_id)).toEqual(["recent"]);
  });

  it("a release tour older than the window AND not among the most-recent few is excluded", () => {
    const tours = [
      releaseTour("old", "2026-01-01"),
      releaseTour("a", "2026-10-10"),
      releaseTour("b", "2026-10-11"),
      releaseTour("c", "2026-10-12"),
    ];
    const result = resolveEligibleTours(undefined, tours, NOW).map((t) => t.tour_id);
    expect(result).not.toContain("old");
    expect(result).toEqual(expect.arrayContaining(["a", "b", "c"]));
  });

  it("an old release tour is still kept if it's one of the few most-recent releases overall (clustered-releases case)", () => {
    // Only two release tours exist at all, both outside the 14-day
    // window - the "most recent N" clause keeps them from both
    // vanishing, since there's nothing more recent to replace them.
    const tours = [releaseTour("old-1", "2026-01-01"), releaseTour("old-2", "2026-01-05")];
    const result = resolveEligibleTours(undefined, tours, NOW).map((t) => t.tour_id);
    expect(result.sort()).toEqual(["old-1", "old-2"]);
  });

  it("a release tour with no releasedAt is excluded (never silently always-on)", () => {
    const result = resolveEligibleTours(undefined, [releaseTour("no-date", undefined)], NOW);
    expect(result).toEqual([]);
  });

  it("onboarding tours are never subject to the recency rule", () => {
    const onboarding: TourDefinition = {
      tour_id: "onboarding",
      title: "Onboarding",
      type: "onboarding",
      introduced_in: "0",
      category: "getting-started",
      steps: [{ id: "s", target: "t", heading: "h", body: "b" }],
    };
    const result = resolveEligibleTours(undefined, [onboarding], NOW);
    expect(result.map((t) => t.tour_id)).toEqual(["onboarding"]);
  });
});
