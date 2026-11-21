import { hasAnyPermission, hasPermission, type Me } from "../api";
import type { PermissionPredicate, TourApplicability, TourDefinition, TourStep } from "./types";
import { isWithinWhatsNewWindow, mostRecentReleaseDates } from "./releaseLifecycle";

export function evaluatePermissionPredicate(me: Me | null | undefined, predicate: PermissionPredicate): boolean {
  if ("any" in predicate) return hasAnyPermission(me, predicate.any);
  if ("all" in predicate) return predicate.all.every((k) => hasPermission(me, k));
  if ("and" in predicate) return predicate.and.every((p) => evaluatePermissionPredicate(me, p));
  if ("or" in predicate) return predicate.or.some((p) => evaluatePermissionPredicate(me, p));
  return false;
}

/**
 * Tour-level eligibility. Every present field on `applicability` must
 * match (AND) - a tour with no `applicability` is open to any
 * authenticated user.
 */
export function evaluateTourApplicability(me: Me | null | undefined, applicability: TourApplicability | undefined): boolean {
  if (!applicability) return true;
  if (!me) return false;

  if (applicability.isPortalAdmin !== undefined && me.is_portal_admin !== applicability.isPortalAdmin) {
    return false;
  }
  if (applicability.isBusinessPartner !== undefined && me.is_business_partner !== applicability.isBusinessPartner) {
    return false;
  }
  if (applicability.assignmentTypes && applicability.assignmentTypes.length > 0) {
    const held = new Set(me.client_relationships.map((r) => r.assignment_type));
    if (!applicability.assignmentTypes.some((t) => held.has(t))) return false;
  }
  if (applicability.requiresAllPermissions && !applicability.requiresAllPermissions.every((k) => hasPermission(me, k))) {
    return false;
  }
  if (applicability.requiresAnyPermission && !hasAnyPermission(me, applicability.requiresAnyPermission)) {
    return false;
  }
  return true;
}

export function evaluateStepPermission(me: Me | null | undefined, step: TourStep): boolean {
  if (!step.permission) return true;
  return evaluatePermissionPredicate(me, step.permission);
}

/**
 * The resolved step sequence for a given viewer: every step whose
 * `permission` predicate fails is REMOVED entirely (never merely hidden),
 * so the visible step counter always reflects the true, renumbered total.
 */
export function resolveTourSteps(me: Me | null | undefined, tour: TourDefinition): TourStep[] {
  return tour.steps.filter((step) => evaluateStepPermission(me, step));
}

/**
 * Tours the viewer is currently eligible for, regardless of prior
 * tour-state. A `type: "release"` tour additionally has to still be
 * "recent" under the What's New lifecycle policy (see
 * releaseLifecycle.ts) - this is the single place that rule is applied,
 * so both auto-offer and the Product Tours library (which both read
 * this same function's output) age a release tour out identically and
 * automatically, with no second place to remember to update.
 */
export function resolveEligibleTours(me: Me | null | undefined, allTours: readonly TourDefinition[], now: Date = new Date()): TourDefinition[] {
  const recentDates = mostRecentReleaseDates(
    allTours.filter((t) => t.type === "release" && t.releasedAt).map((t) => t.releasedAt!),
  );
  return allTours.filter((t) => {
    if (!evaluateTourApplicability(me, t.applicability) || resolveTourSteps(me, t).length === 0) return false;
    if (t.type !== "release") return true;
    if (!t.releasedAt) return false;
    return isWithinWhatsNewWindow(t.releasedAt, now) || recentDates.has(t.releasedAt);
  });
}

/**
 * Whether a viewer may run a tour at all, ignoring the What's New recency
 * window: its applicability gate passes and at least one step survives
 * the step-level permission filter. Used for manual launches (What's New
 * "Show me", a restored breadcrumb) so an aged-out release tour can still
 * be replayed by someone eligible - and never by anyone else.
 */
export function canLaunchTour(me: Me | null | undefined, tour: TourDefinition): boolean {
  return evaluateTourApplicability(me, tour.applicability) && resolveTourSteps(me, tour).length > 0;
}
