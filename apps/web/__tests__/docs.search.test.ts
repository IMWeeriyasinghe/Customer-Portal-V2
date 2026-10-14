import { describe, it, expect } from "vitest";
import { matchesDocSearch, searchDocSections } from "@/lib/docs/search";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";

describe("matchesDocSearch", () => {
  it("empty query matches everything", () => {
    expect(matchesDocSearch(ALL_DOC_SECTIONS[0], "")).toBe(true);
    expect(matchesDocSearch(ALL_DOC_SECTIONS[0], "   ")).toBe(true);
  });

  it("matches by keyword even when the word never appears in the title", () => {
    const leave = ALL_DOC_SECTIONS.find((s) => s.id === "leave")!;
    expect(matchesDocSearch(leave, "pto")).toBe(true);
    expect(matchesDocSearch(leave, "leave balance")).toBe(true);
  });

  it("is case-insensitive", () => {
    const leave = ALL_DOC_SECTIONS.find((s) => s.id === "leave")!;
    expect(matchesDocSearch(leave, "LEAVE BALANCE")).toBe(true);
  });

  it("matches content/notes text, not just title/summary/keywords", () => {
    const entra = ALL_DOC_SECTIONS.find((s) => s.id === "entra-match")!;
    expect(matchesDocSearch(entra, "object id")).toBe(true);
  });
});

describe("searchDocSections - the spec's own example queries", () => {
  const queries = ["client manager access", "leave balance", "invite user", "team scoped", "refresh entra"];

  it.each(queries)('finds at least one relevant section for "%s"', (q) => {
    const results = searchDocSections(ALL_DOC_SECTIONS, q);
    expect(results.length).toBeGreaterThan(0);
  });

  it('"invite user" surfaces Portal Invitations', () => {
    const results = searchDocSections(ALL_DOC_SECTIONS, "invite user");
    expect(results.some((s) => s.id === "portal-invitations")).toBe(true);
  });

  it('"refresh entra" surfaces the Entra Match section', () => {
    const results = searchDocSections(ALL_DOC_SECTIONS, "refresh entra");
    expect(results.some((s) => s.id === "entra-match")).toBe(true);
  });

  it('"team scoped" surfaces Team Assignments', () => {
    const results = searchDocSections(ALL_DOC_SECTIONS, "team scoped");
    expect(results.some((s) => s.id === "team-assignments")).toBe(true);
  });
});
