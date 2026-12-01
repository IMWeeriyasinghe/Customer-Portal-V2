import type { HelpTours } from "../api";
import { isPortalPath } from "../help/context";
import type { TourDefinition } from "./types";

export function toTourDefinitions(data: HelpTours | undefined): TourDefinition[] {
  return (data?.tours ?? []).map((tour) => ({
    ...tour,
    steps: tour.steps.map(({ article_id, route, ...step }) => ({
      ...step,
      ...(route && isPortalPath(route) ? { route } : {}),
      ...(article_id ? { learnMoreSectionId: article_id } : {}),
    })),
  }));
}
