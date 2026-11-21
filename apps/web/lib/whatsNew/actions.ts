import type { WhatsNewFeature, WhatsNewRelease } from "../api";

export interface FeatureActions {
  /** Tour id to replay, only when this viewer can actually run it. */
  showMeTourId: string | null;
  /** Help section id, only when that section is visible to this viewer. */
  learnMoreSectionId: string | null;
  /** Route to open, offered when no tour is available. */
  openRoute: string | null;
}

/**
 * Actions are hidden rather than shown broken: a tour the viewer can't
 * launch or a Help section they can't see simply produces no button. A
 * feature without a launchable tour falls back to opening its page.
 */
export function resolveFeatureActions(
  feature: WhatsNewFeature,
  canLaunchTour: (tourId: string) => boolean,
  visibleDocIds: ReadonlySet<string>,
): FeatureActions {
  const showMeTourId = feature.tour_id && canLaunchTour(feature.tour_id) ? feature.tour_id : null;
  const learnMoreSectionId =
    feature.doc_section_id && visibleDocIds.has(feature.doc_section_id) ? feature.doc_section_id : null;
  const openRoute = !showMeTourId && feature.route && feature.route.startsWith("/") ? feature.route : null;
  return { showMeTourId, learnMoreSectionId, openRoute };
}

/** "18 November 2026", or null when the environment has no recorded date. */
export function formatReleaseDate(iso: string | null): string | null {
  if (!iso) return null;
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

/** The featured release is simply the first one returned: the server already sorted the viewer's own list. */
export function splitReleases(releases: readonly WhatsNewRelease[]): {
  featured: WhatsNewRelease | null;
  previous: WhatsNewRelease[];
} {
  return { featured: releases[0] ?? null, previous: releases.slice(1) };
}
