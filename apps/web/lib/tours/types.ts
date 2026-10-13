export type TourType = "onboarding" | "release";

export type TourCategory = "getting-started" | "whats-new" | "team-access" | "leave" | "management";

export type PermissionPredicate =
  | { any: readonly string[] }
  | { all: readonly string[] }
  | { and: readonly PermissionPredicate[] }
  | { or: readonly PermissionPredicate[] };

/**
 * Tour-level gate. Broader than PermissionPredicate since Client User /
 * Client Manager / Diji CS / Business Partner are relationship-shape data
 * (Me.client_relationships, Me.is_business_partner), not permission keys.
 * All present fields must match (AND) for the tour to be eligible.
 */
export interface TourApplicability {
  requiresAllPermissions?: readonly string[];
  requiresAnyPermission?: readonly string[];
  assignmentTypes?: readonly ("CLIENT_USER" | "CLIENT_MANAGER" | "DIJI_CS")[];
  isBusinessPartner?: boolean;
  isPortalAdmin?: boolean;
}

export interface TourStep {
  id: string;
  /** e.g. "/staff" or "/admin?tab=access" - navigated to via router.push if not already there. */
  route?: string;
  /** Matches a data-tour="<value>" attribute - never a raw CSS selector. */
  target: string;
  heading: string;
  /** Plain text only - never rendered via dangerouslySetInnerHTML. */
  body: string;
  image?: { src: string; alt: string };
  placement?: "top" | "bottom" | "left" | "right" | "auto";
  /** Missing/failing predicate => step is REMOVED from the sequence, never merely hidden. */
  permission?: PermissionPredicate;
  /** Opens /help?section=<id> in a new tab - the detailed explanation lives in the User Guide, not the popover. */
  learnMoreSectionId?: string;
}

export interface TourDefinition {
  /** Stable forever, persisted key (UserTourState.tour_id) - never reused for a different tour. */
  tour_id: string;
  title: string;
  type: TourType;
  /** Informational only - never used for eligibility. */
  introduced_in: string;
  /**
   * Required for `type: "release"` tours (ISO "YYYY-MM-DD"), the date
   * that release actually shipped. Consulted by
   * `lib/tours/releaseLifecycle.ts` to decide whether a release tour is
   * still "recent" enough to stay eligible for What's New (auto-offer
   * and the Product Tours library both read the same `resolveEligibleTours`
   * output, so this is the single source of truth - no second,
   * driftable recency rule). Unused for `type: "onboarding"` tours,
   * which are never time-limited.
   */
  releasedAt?: string;
  /** Display-only grouping for the Product Tours / What's New library - never used in eligibility logic. */
  category: TourCategory;
  applicability?: TourApplicability;
  steps: readonly TourStep[];
}
