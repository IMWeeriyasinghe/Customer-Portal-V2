import type { WhatsNewFeature, WhatsNewRelease } from "../api";

export interface FeatureActions {
  /** Tour id to replay, only when this viewer can actually run it. */
  showMeTourId: string | null;
  /** Help section id, only when that section is visible to this viewer. */
  learnMoreSectionId: string | null;
  /** In-portal route to open (never the page the viewer is already on). */
  openRoute: string | null;
}

/**
 * Actions are hidden rather than shown broken: a tour the viewer can't
 * launch or a Help section they can't see simply produces no button. Open
 * goes straight to the feature (2.24.0: offered alongside Show me), but
 * only for an in-portal path, and never to the page already being viewed.
 * The route itself still enforces its own authorization.
 */
export function resolveFeatureActions(
  feature: WhatsNewFeature,
  canLaunchTour: (tourId: string) => boolean,
  visibleDocIds: ReadonlySet<string>,
  currentPath = "/whats-new",
): FeatureActions {
  const showMeTourId = feature.tour_id && canLaunchTour(feature.tour_id) ? feature.tour_id : null;
  const learnMoreSectionId =
    feature.doc_section_id && visibleDocIds.has(feature.doc_section_id) ? feature.doc_section_id : null;
  const route = feature.route;
  const openRoute =
    route && route.startsWith("/") && !route.startsWith("//") && route.split("?")[0] !== currentPath ? route : null;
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

export const CATEGORY_LABEL: Record<string, string> = {
  "client-services": "Client Services",
  merchandise: "Merchandise",
  leave: "Leave",
  "team-access": "Team & Access",
  management: "Management",
  help: "Help",
};

export interface FeatureItem {
  feature: WhatsNewFeature;
  release: WhatsNewRelease;
}

/** Every visible feature with its release, newest release first (the server's order). */
export function flattenFeatures(releases: readonly WhatsNewRelease[]): FeatureItem[] {
  return releases.flatMap((release) => release.features.map((feature) => ({ feature, release })));
}

/**
 * "New for You": unread announcements, newest first - plus any acknowledged
 * during this visit (`just_read`), so a card never jumps out of the section
 * while the user is reading it. Derived only from the server-filtered list.
 */
export function newForYou(releases: readonly WhatsNewRelease[]): FeatureItem[] {
  return flattenFeatures(releases).filter(({ feature }) => feature.is_new || feature.just_read);
}

function normalise(text: string): string {
  return text.toLocaleLowerCase();
}

/**
 * Case-insensitive search over the already-authorized catalogue: feature
 * title, description and category (key and label), release title, summary
 * and version. Every whitespace-separated term must match somewhere.
 * Newest matches first. Pure filtering - never acknowledges anything.
 */
export function searchFeatures(releases: readonly WhatsNewRelease[], query: string): FeatureItem[] {
  const terms = normalise(query).split(/\s+/).filter(Boolean);
  if (terms.length === 0) return [];
  return flattenFeatures(releases).filter(({ feature, release }) => {
    const haystack = normalise(
      [
        feature.title,
        feature.description,
        feature.category,
        CATEGORY_LABEL[feature.category] ?? "",
        release.title,
        release.summary,
        release.version,
        `v${release.version}`,
      ].join(" \u0000 "),
    );
    return terms.every((t) => haystack.includes(t));
  });
}

/** Splits text into plain and matching segments for highlighting. */
export function highlightSegments(text: string, query: string): { text: string; match: boolean }[] {
  const terms = [...new Set(normalise(query).split(/\s+/).filter(Boolean))];
  if (terms.length === 0) return [{ text, match: false }];
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(${escaped.join("|")})`, "gi");
  return text
    .split(re)
    .filter((part) => part.length > 0)
    .map((part) => ({ text: part, match: terms.includes(normalise(part)) }));
}
