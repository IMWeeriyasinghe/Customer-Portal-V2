import type { TourApplicability, TourCategory } from "../tours/types";

/**
 * A doc section's eligibility gate is structurally identical to a tour's
 * (same /me-derived permission/relationship shape) - reusing
 * TourApplicability keeps one evaluator (predicate.ts's
 * evaluateTourApplicability) authoritative for both, instead of a second,
 * driftable copy of the same logic.
 */
export type DocApplicability = TourApplicability;

export interface DocSection {
  /** Stable forever - used in "Learn more" links and /help?section=<id> deep links. */
  id: string;
  title: string;
  category: TourCategory;
  /** The portal route/feature this documents - informational only, never navigated to automatically. */
  route?: string;
  applicability?: DocApplicability;
  /** Plain-text paragraphs only - never raw HTML, never dangerouslySetInnerHTML. */
  content: readonly string[];
  image?: { src: string; alt: string };
  sortOrder: number;
}
