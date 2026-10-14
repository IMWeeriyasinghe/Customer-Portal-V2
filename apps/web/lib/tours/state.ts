import type { TourState } from "../api";
import type { TourDefinition } from "./types";

const MAYBE_LATER_RETRY_MS = 24 * 60 * 60 * 1000;

export const ONBOARDING_TOUR_PRIORITY = [
  "onboarding-portal-admin",
  "onboarding-diji-cs",
  "onboarding-client-manager",
  "onboarding-client-user",
] as const;

export type ResolvedTourStatus = TourState["status"] | "never_shown";

export function resolveStatus(tourId: string, states: readonly TourState[]): ResolvedTourStatus {
  return states.find((s) => s.tour_id === tourId)?.status ?? "never_shown";
}

function updatedAt(tourId: string, states: readonly TourState[]): string | null {
  return states.find((s) => s.tour_id === tourId)?.updated_at ?? null;
}

/**
 * Whether a tour should still be auto-offered (prompted without the
 * viewer asking) right now. "offered"/"never_shown" -> yes.
 * "maybe_later" -> yes only once 24h have passed since the last decision
 * (no cap on repeat deferrals - it only ever delays, never permanently
 * suppresses). "started" -> yes (resume). "completed"/"skipped" -> never
 * again - those stop auto-prompting forever, but the tour stays
 * permanently available for manual replay via resolveEligibleTours.
 */
export function shouldAutoOffer(tourId: string, states: readonly TourState[], now: Date = new Date()): boolean {
  const status = resolveStatus(tourId, states);
  if (status === "never_shown" || status === "offered" || status === "started") return true;
  if (status === "completed" || status === "skipped") return false;
  if (status === "maybe_later") {
    const last = updatedAt(tourId, states);
    if (!last) return true;
    return now.getTime() - new Date(last).getTime() >= MAYBE_LATER_RETRY_MS;
  }
  return false;
}

/** The single onboarding tour to auto-offer a viewer eligible for more than one, most-privileged first. */
export function pickOnboardingTour(eligibleOnboardingIds: readonly string[]): string | null {
  for (const id of ONBOARDING_TOUR_PRIORITY) {
    if (eligibleOnboardingIds.includes(id)) return id;
  }
  // Fallback: any authenticated non-admin/non-CS/non-manager viewer
  // (including a pure Business Partner, who has zero client_relationships
  // and no assignment-type match) still gets the baseline onboarding tour
  // - BP's accessible UI surface is governed by baseline permissions
  // regardless of is_business_partner.
  return eligibleOnboardingIds.includes("onboarding-client-user") ? "onboarding-client-user" : null;
}

/**
 * Lit when >=1 eligible RELEASE tour is due for auto-offer right now
 * (never_shown, or a maybe_later past its 24h window) - an "offered"
 * status alone does NOT clear the badge, only an explicit start/skip/
 * complete action does (see upsert semantics in repositories/tour_state).
 */
export function hasUnacknowledgedReleaseTour(
  eligibleTours: readonly TourDefinition[],
  states: readonly TourState[],
  now: Date = new Date(),
): boolean {
  return eligibleTours.some((t) => {
    if (t.type !== "release") return false;
    const status = resolveStatus(t.tour_id, states);
    if (status === "never_shown") return true;
    if (status === "maybe_later") return shouldAutoOffer(t.tour_id, states, now);
    return false;
  });
}
