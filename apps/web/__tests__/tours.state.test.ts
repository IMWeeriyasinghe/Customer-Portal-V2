import { describe, it, expect } from "vitest";
import type { TourState } from "@/lib/api";
import { hasUnacknowledgedReleaseTour, pickOnboardingTour, shouldAutoOffer } from "@/lib/tours/state";
import type { TourDefinition } from "@/lib/tours/types";

function state(overrides: Partial<TourState>): TourState {
  return {
    tour_id: "t1",
    status: "offered",
    last_step_index: 0,
    completed_at: null,
    updated_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("shouldAutoOffer", () => {
  it("never_shown and offered always auto-offer", () => {
    expect(shouldAutoOffer("t1", [])).toBe(true);
    expect(shouldAutoOffer("t1", [state({ status: "offered" })])).toBe(true);
  });

  it("completed and skipped never auto-offer again", () => {
    expect(shouldAutoOffer("t1", [state({ status: "completed" })])).toBe(false);
    expect(shouldAutoOffer("t1", [state({ status: "skipped" })])).toBe(false);
  });

  it("maybe_later re-offers only once 24h have elapsed, never before", () => {
    const now = new Date("2026-10-13T12:00:00Z");
    const tenHoursAgo = new Date("2026-10-13T02:00:00Z").toISOString();
    const twentyFiveHoursAgo = new Date("2026-10-12T11:00:00Z").toISOString();
    expect(shouldAutoOffer("t1", [state({ status: "maybe_later", updated_at: tenHoursAgo })], now)).toBe(false);
    expect(shouldAutoOffer("t1", [state({ status: "maybe_later", updated_at: twentyFiveHoursAgo })], now)).toBe(true);
  });

  it("maybe_later has no cap on repeated deferrals - still re-offers after another 24h window", () => {
    const now = new Date("2026-11-01T00:00:00Z");
    const stillOld = new Date("2026-10-30T00:00:00Z").toISOString();
    expect(shouldAutoOffer("t1", [state({ status: "maybe_later", updated_at: stillOld })], now)).toBe(true);
  });
});

describe("pickOnboardingTour", () => {
  it("picks most-privileged first when several onboarding tours are eligible", () => {
    expect(pickOnboardingTour(["onboarding-client-user", "onboarding-client-manager"])).toBe(
      "onboarding-client-manager",
    );
    expect(pickOnboardingTour(["onboarding-portal-admin", "onboarding-diji-cs"])).toBe("onboarding-portal-admin");
  });

  it("falls back to onboarding-client-user for a pure Business Partner with no other eligible onboarding tour", () => {
    expect(pickOnboardingTour(["onboarding-client-user"])).toBe("onboarding-client-user");
  });

  it("returns null when nothing is eligible", () => {
    expect(pickOnboardingTour([])).toBe(null);
  });
});

describe("hasUnacknowledgedReleaseTour", () => {
  const release: TourDefinition = {
    tour_id: "r1",
    title: "R",
    type: "release",
    introduced_in: "0",
    category: "whats-new",
    steps: [{ id: "s", target: "t", heading: "h", body: "b" }],
  };
  const onboarding: TourDefinition = { ...release, tour_id: "o1", type: "onboarding" };

  it("lights for a never-shown release tour", () => {
    expect(hasUnacknowledgedReleaseTour([release], [])).toBe(true);
  });

  it("does not light for an onboarding tour, even if never shown", () => {
    expect(hasUnacknowledgedReleaseTour([onboarding], [])).toBe(false);
  });

  it("clears once the release tour has been started", () => {
    expect(hasUnacknowledgedReleaseTour([release], [state({ tour_id: "r1", status: "started" })])).toBe(false);
  });

  it("clears once completed or skipped, and does not relight", () => {
    expect(hasUnacknowledgedReleaseTour([release], [state({ tour_id: "r1", status: "completed" })])).toBe(false);
    expect(hasUnacknowledgedReleaseTour([release], [state({ tour_id: "r1", status: "skipped" })])).toBe(false);
  });

  it("an offered-but-not-acknowledged tour does NOT clear the badge", () => {
    expect(hasUnacknowledgedReleaseTour([release], [state({ tour_id: "r1", status: "offered" })])).toBe(false);
    // offered is not "unacknowledged-lit" either (it was shown, just not yet
    // acted on) - only never_shown/due-maybe_later light the badge.
  });
});
