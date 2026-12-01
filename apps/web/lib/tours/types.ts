export type TourType = "onboarding" | "release";

export type TourCategory = "getting-started" | "whats-new" | "team-access" | "leave" | "management";

/** A step the API has already decided this viewer may see. */
export interface TourStep {
  id: string;
  /** e.g. "/staff" or "/admin?tab=access" - navigated to via router.push if not already there. */
  route?: string;
  /** Matches a data-tour="<value>" attribute - never a raw CSS selector. */
  target: string;
  heading: string;
  /** Plain text only - never rendered via dangerouslySetInnerHTML. */
  body: string;
  placement?: "top" | "bottom" | "left" | "right" | "auto";
  /** Opens this help article in the drawer. Absent when the viewer can't open the article. */
  learnMoreSectionId?: string;
}

/**
 * Tours are defined and filtered by the API (apps/api/app/help_centre/tours.py),
 * so restricted tour text never reaches the browser.
 */
export interface TourDefinition {
  /** Stable forever, persisted key (UserTourState.tour_id) - never reused for a different tour. */
  tour_id: string;
  title: string;
  type: TourType;
  /** Display-only grouping for the Guided Tours menu. */
  category: TourCategory;
  /** False for an older release tour: replayable from What's New, but never offered or listed. */
  listed: boolean;
  steps: readonly TourStep[];
}
