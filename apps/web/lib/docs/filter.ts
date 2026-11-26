import type { Me } from "../api";
import { evaluateTourApplicability } from "../tours/predicate";
import type { DocSection } from "./types";

/** Sections the viewer is currently eligible for, sorted for stable display. */
export function resolveEligibleDocSections(me: Me | null | undefined, allSections: readonly DocSection[]): DocSection[] {
  return allSections
    .filter((s) => evaluateTourApplicability(me, s.applicability))
    .slice()
    .sort((a, b) => a.sortOrder - b.sortOrder);
}
