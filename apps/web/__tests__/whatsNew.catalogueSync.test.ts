import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { ALL_TOURS } from "@/lib/tours/definitions";
import { helpArticleIds } from "./helpers/helpCatalogue";

/**
 * The What's New catalogue lives in the API (apps/api/app/whats_new/catalogue.py)
 * but its tour_id / doc_section_id values point at frontend definitions. This
 * fails if a referenced tour or Help section is renamed or removed, so a
 * "Show me" / "Learn more" can never silently point at nothing.
 */
const catalogue = readFileSync(resolve(__dirname, "../../api/app/whats_new/catalogue.py"), "utf8");

function values(field: string): string[] {
  return [...catalogue.matchAll(new RegExp(`${field}="([^"]+)"`, "g"))].map((m) => m[1]);
}

describe("What's New catalogue references", () => {
  it("references at least one tour and one Help section (the regex is still matching)", () => {
    expect(values("tour_id").length).toBeGreaterThan(0);
    expect(values("doc_section_id").length).toBeGreaterThan(0);
  });

  it("every tour_id exists", () => {
    const known = new Set(ALL_TOURS.map((t) => t.tour_id));
    for (const id of values("tour_id")) expect(known, id).toContain(id);
  });

  it("every doc_section_id exists", () => {
    const known = helpArticleIds();
    expect(known.size).toBeGreaterThan(17);
    for (const id of values("doc_section_id")) expect(known, id).toContain(id);
  });

  it("every route is an in-portal path that exists in the app router", () => {
    for (const route of values("route")) {
      expect(route.startsWith("/"), route).toBe(true);
      const path = route.split("?")[0];
      const page = resolve(__dirname, `../app${path === "/" ? "" : path}/page.tsx`);
      expect(() => readFileSync(page), route).not.toThrow();
    }
  });
});
