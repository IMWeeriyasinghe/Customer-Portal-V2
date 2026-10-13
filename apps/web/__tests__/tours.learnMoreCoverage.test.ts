import { describe, expect, it } from "vitest";
import { ALL_TOURS } from "../lib/tours/definitions";
import { ALL_DOC_SECTIONS } from "../lib/docs/sections";

/**
 * Audits every tour step's `learnMoreSectionId` against the real set of
 * DocSection ids - a step that names a section that doesn't exist (a
 * typo, or a section later renamed/removed) would otherwise silently
 * open an empty/blank Help drawer the first time a user clicks "Learn
 * more", never caught by any other test. Static, source-level, no DOM.
 */
describe("Learn More section id coverage", () => {
  const realDocIds = new Set(ALL_DOC_SECTIONS.map((s) => s.id));

  it("every learnMoreSectionId referenced by a tour step names a real DocSection", () => {
    const broken: string[] = [];
    for (const tour of ALL_TOURS) {
      for (const step of tour.steps) {
        if (step.learnMoreSectionId && !realDocIds.has(step.learnMoreSectionId)) {
          broken.push(`${tour.tour_id} / ${step.id} -> "${step.learnMoreSectionId}"`);
        }
      }
    }
    expect(broken).toEqual([]);
  });

  it("at least one tour step actually has a learnMoreSectionId (the mapping mechanism itself is exercised)", () => {
    const withLearnMore = ALL_TOURS.flatMap((t) => t.steps).filter((s) => s.learnMoreSectionId);
    expect(withLearnMore.length).toBeGreaterThan(0);
  });
});
