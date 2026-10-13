import { hasAnyPermission, hasPermission, type Me } from "../api";
import type { PermissionPredicate, TourApplicability, TourDefinition, TourStep } from "./types";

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

/** Tours the viewer is currently eligible for, regardless of prior tour-state. */
export function resolveEligibleTours(me: Me | null | undefined, allTours: readonly TourDefinition[]): TourDefinition[] {
  return allTours.filter((t) => evaluateTourApplicability(me, t.applicability) && resolveTourSteps(me, t).length > 0);
}
