import type { TourApplicability, TourCategory } from "../tours/types";

/**
 * A doc section's eligibility gate is structurally identical to a tour's
 * (same /me-derived permission/relationship shape) - reusing
 * TourApplicability keeps one evaluator (predicate.ts's
 * evaluateTourApplicability) authoritative for both, instead of a second,
 * driftable copy of the same logic.
 */
export type DocApplicability = TourApplicability;

export interface DocImage {
  /**
   * Omitted while a screenshot is unavailable: a short text note is shown
   * instead. Never point this at public/, which is served without sign-in.
   */
  src?: string;
  alt: string;
  caption?: string;
}

export interface DocSection {
  /** Stable forever - used in "Learn more" links, /help?section=<id> deep links, and relatedSectionIds. */
  id: string;
  title: string;
  /** One-line summary shown in the left-nav list and search results. */
  summary: string;
  category: TourCategory;
  /** The portal route/feature this documents - informational only, never navigated to automatically. */
  route?: string;
  applicability?: DocApplicability;
  /** Extra search terms beyond title/summary/content - synonyms, old names, related phrases. */
  keywords?: readonly string[];
  /** Plain-text paragraphs only - never raw HTML, never dangerouslySetInnerHTML. */
  content: readonly string[];
  /** Ordered how-to steps, rendered as a numbered list. */
  steps?: readonly string[];
  /** Important caveats/warnings, rendered visually distinct from body copy. */
  notes?: readonly string[];
  /** "When would I actually do this" examples. */
  scenarios?: readonly string[];
  /** Known limitations/behaviour boundaries - set expectations, don't just sell the feature. */
  limitations?: readonly string[];
  /** Screenshots - none are populated yet in this environment (no browser-automation tool available to capture real Dev screenshots); the field exists so they can be added later without a schema change. */
  images?: readonly DocImage[];
  /** Other section ids this one links to, shown as "Related" at the end of the section. */
  relatedSectionIds?: readonly string[];
  sortOrder: number;
}
